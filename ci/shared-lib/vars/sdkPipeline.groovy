// Shared Library 入口：定义可重用的 SDK 编译流水线
// 用法：sdkPipeline(product: 'av-sdk', platforms: ['android', 'ios'], ...)

def call(Map cfg) {
    // ---------- 参数与默认值 ----------
    cfg.platforms     = cfg.platforms     ?: ['android', 'ios', 'windows', 'macos', 'linux']
    cfg.portal        = cfg.portal        ?: 'https://portal.local'
    cfg.notifyGroup   = cfg.notifyGroup   ?: []
    cfg.qualityGate   = cfg.qualityGate   ?: [coverageMin: 0.6]

    // ---------- 通道判定 ----------
    def channel = detectChannel(env.BRANCH_NAME, env.TAG_NAME)
    def version = readVersion()
    def buildId = "b${env.BUILD_NUMBER}"
    def gitSha  = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
    def fullVer = composeFullVersion(version, channel, buildId, gitSha)

    pipeline {
        agent none
        options {
            timestamps()
            ansiColor('xterm')
            timeout(time: 90, unit: 'MINUTES')
            buildDiscarder(logRotator(numToKeepStr: '50', artifactNumToKeepStr: '20'))
            disableConcurrentBuilds()
        }
        environment {
            PRODUCT      = "${cfg.product}"
            CHANNEL      = "${channel}"
            VERSION      = "${version}"
            BUILD_ID     = "${buildId}"
            GIT_SHA      = "${gitSha}"
            FULL_VERSION = "${fullVer}"
            PORTAL_URL   = "${cfg.portal}"
        }
        stages {
            stage('Checkout') {
                agent { label 'master' }
                steps {
                    checkout scm
                    sh 'git submodule update --init --recursive --depth 1'
                    echo "▶ Building ${PRODUCT} ${FULL_VERSION}  channel=${CHANNEL}"
                }
            }

            stage('Lint & Static Analysis') {
                agent { label 'docker' }
                when {
                    expression { return channel != 'dev' || env.BRANCH_NAME ==~ /(?i)^(feature|bugfix|hotfix)\/.*/ }
                }
                steps {
                    script {
                        parallel(
                            'cpp-lint': { sh './ci/scripts/lint-cpp.sh' },
                            'commitlint': { sh './ci/scripts/commitlint.sh' },
                            'sonar': {
                                if (cfg.qualityGate.sonarQualityGate) {
                                    withCredentials([string(credentialsId: 'sonar-token', variable: 'SONAR_TOKEN')]) {
                                        sh './ci/scripts/sonar-scan.sh'
                                    }
                                }
                            }
                        )
                    }
                }
            }

            stage('Build Matrix') {
                steps {
                    script {
                        def jobs = [:]
                        cfg.platforms.each { plat ->
                            jobs[plat] = {
                                node(agentForPlatform(plat)) {
                                    checkout scm
                                    sh 'git submodule update --init --recursive --depth 1'
                                    buildPlatform(plat, cfg, channel)
                                    junit allowEmptyResults: true, testResults: "build/${plat}/junit*.xml"
                                    stash name: "artifacts-${plat}", includes: "build/${plat}/dist/**"
                                    stash name: "symbols-${plat}",   includes: "build/${plat}/symbols/**"
                                }
                            }
                        }
                        parallel jobs
                    }
                }
            }

            stage('Quality Gate') {
                agent { label 'docker' }
                steps {
                    script {
                        def cov = readCoverage()
                        echo "Total coverage: ${cov}"
                        if (cov < cfg.qualityGate.coverageMin) {
                            error "Coverage ${cov} below threshold ${cfg.qualityGate.coverageMin}"
                        }
                    }
                }
            }

            stage('Package & Sign') {
                agent { label 'linux' }
                steps {
                    script {
                        cfg.platforms.each { plat ->
                            unstash "artifacts-${plat}"
                            unstash "symbols-${plat}"
                        }
                        sh './ci/scripts/package.sh'
                        if (channel in ['rc', 'release', 'hotfix']) {
                            withCredentials([
                                file(credentialsId: 'gpg-sign-key', variable: 'GPG_KEY'),
                            ]) {
                                sh './ci/scripts/sign.sh'
                            }
                        }
                    }
                }
            }

            stage('Approval') {
                when { expression { return channel == 'release' } }
                steps {
                    timeout(time: 24, unit: 'HOURS') {
                        input(
                            message: "Promote ${FULL_VERSION} to release?",
                            ok: 'Approve',
                            submitter: 'release-managers,dev-leads',
                            submitterParameter: 'APPROVER',
                        )
                    }
                }
            }

            stage('Publish to Portal') {
                agent { label 'linux' }
                steps {
                    withCredentials([string(credentialsId: 'portal-upload-token', variable: 'PORTAL_TOKEN')]) {
                        sh './ci/scripts/publish.sh'
                    }
                }
            }
        }

        post {
            success { notify(cfg, 'success') }
            failure { notify(cfg, 'failure') }
            unstable { notify(cfg, 'unstable') }
            aborted { notify(cfg, 'aborted') }
            always {
                cleanWs(deleteDirs: true, notFailBuild: true)
            }
        }
    }
}

// ---------- 工具函数 ----------

def detectChannel(String branch, String tag) {
    if (tag) {
        if (tag ==~ /v\d+\.\d+\.\d+-hotfix\.\d+/) return 'hotfix'
        if (tag ==~ /v\d+\.\d+\.\d+-rc\.\d+/)     return 'rc'
        if (tag ==~ /v\d+\.\d+\.\d+/)              return 'release'
    }
    if (!branch) return 'dev'
    if (branch == 'develop')                   return 'alpha'
    if (branch ==~ /release\/.+/)              return 'beta'
    if (branch ==~ /hotfix\/.+/)               return 'hotfix'
    return 'dev'
}

def readVersion() {
    return sh(returnStdout: true, script: 'cat VERSION 2>/dev/null || echo "0.0.0"').trim()
}

def composeFullVersion(String v, String channel, String buildId, String sha) {
    if (channel == 'release') {
        return "${v}+${buildId}.${sha}"
    }
    return "${v}-${channel}+${buildId}.${sha}"
}

def agentForPlatform(String plat) {
    switch (plat) {
        case 'android': return 'linux && android'
        case 'ios':     return 'macos && ios'
        case 'macos':   return 'macos'
        case 'windows': return 'windows'
        case 'linux':   return 'linux'
        default:        error "Unknown platform: ${plat}"
    }
}

def buildPlatform(String plat, Map cfg, String channel) {
    def buildType = (channel in ['release', 'hotfix']) ? 'Release' : 'RelWithDebInfo'
    withEnv([
        "BUILD_TYPE=${buildType}",
        "PLATFORM=${plat}",
    ]) {
        if (isUnix()) {
            sh "./ci/scripts/build-${plat}.sh"
        } else {
            bat "ci\\scripts\\build-${plat}.cmd"
        }
    }
}

def readCoverage() {
    if (!fileExists('build/coverage/summary.json')) return 1.0
    def j = readJSON file: 'build/coverage/summary.json'
    return j.line_rate as double
}

def notify(Map cfg, String status) {
    def color  = [success: 'green', failure: 'red', unstable: 'yellow', aborted: 'gray'][status]
    def emoji  = [success: '✅',    failure: '❌',  unstable: '⚠️',   aborted: '⏹️'][status]
    def msg = """${emoji} *${env.JOB_NAME} #${env.BUILD_NUMBER}* ${status.toUpperCase()}
- Product : ${env.PRODUCT}
- Version : ${env.FULL_VERSION}
- Channel : ${env.CHANNEL}
- Commit  : ${env.GIT_SHA}
- Branch  : ${env.BRANCH_NAME ?: env.TAG_NAME}
- URL     : ${env.BUILD_URL}
"""
    cfg.notifyGroup.each { tgt ->
        if (tgt.startsWith('dingtalk-')) {
            // 调用 DingTalk plugin
            try {
                dingtalk(robot: tgt, type: 'MARKDOWN', title: "${env.PRODUCT} ${status}", text: [msg])
            } catch (e) { echo "DingTalk notify failed: ${e}" }
        } else if (tgt.startsWith('email:')) {
            emailext(
                to: tgt.substring(6),
                subject: "[${status.toUpperCase()}] ${env.JOB_NAME} #${env.BUILD_NUMBER}",
                body: msg,
                mimeType: 'text/plain',
            )
        }
    }
}