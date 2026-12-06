# macOS 安装指南 / macOS installation guide

## 简体中文

### 桌面预览包

Apple Silicon 可打开 DMG，或解压 ZIP。Intel Mac 请解压 ZIP。把 `Sync Hub.app` 拖入可写的 Applications 目录，在 Finder 双击启动。包内置 Python 和 Rclone，界面在原生窗口中打开。初次体验请另建两处临时目录。

本机编译的 ARM64 预览包最低系统为 macOS 26.0，已经在 macOS 26.2 上通过应用与归档校验。该版本使用临时签名，正式分发仍需要 Apple Developer ID 签名及公证。macOS 数据保存在当前用户的 Application Support 中，替换 App 可保留任务、数据库和日志。卸载时退出应用后移除 App，数据可另外清理。

### 获取 GitHub 编译产物

打开成功的 **Build macOS preview** 运行，下载对应架构的 Artifact。Apple Silicon 提供 DMG、ZIP 和 SHA-256 文件，Intel 提供 ZIP 和 SHA-256 文件。构建产物保留 30 天。0.3.1 预览版通过了 Apple Silicon macOS 26 和 Intel macOS 15 的 GitHub Actions 测试。正式发布时可另将安装包上传到对应的 GitHub Release。 [GitHub Actions 构建记录](https://github.com/vincent-mar/sync-hub/actions/workflows/build-macos.yml)

源码预览和完整打包规划分别见[离线原型](../prototype/preview.html)和[发布设计](packaging.md)。

## English

### Desktop preview

On Apple Silicon, open the DMG or unpack the ZIP. On Intel Macs, unpack the ZIP. Drag `Sync Hub.app` to a writable Applications folder and open it in Finder. The bundle includes Python and Rclone and opens the interface in a native window. Use temporary directories for an initial trial.

The local ARM64 bundle requires macOS 26.0 or newer and was checked on macOS 26.2. It uses ad hoc signing. Public distribution still requires Apple Developer ID signing and notarization. Replacing the app preserves settings, task history, and logs under your user's Application Support directory. To uninstall, quit and remove the app. Data can be removed separately.

### GitHub build downloads

Open a successful **Build macOS preview** run and download the artifact for your architecture. The Apple Silicon artifact contains a DMG, ZIP, and SHA-256 file. The Intel artifact contains a ZIP and SHA-256 file. Artifacts are retained for 30 days. Preview 0.3.1 passed GitHub Actions checks on Apple Silicon macOS 26 and Intel macOS 15. Release installers can be attached to a published GitHub Release. [GitHub Actions builds](https://github.com/vincent-mar/sync-hub/actions/workflows/build-macos.yml)

See the [offline prototype](../prototype/preview.html) and the [packaging design](packaging.md).
