# macOS 安装指南 / macOS installation guide

## 简体中文

### 桌面预览包

选择与你的架构匹配的 DMG。在 Finder 打开镜像，把 `Sync Hub.app` 拖入可写的 Applications 目录，在 Finder 双击启动。也可以解压 ZIP 后打开 App。包内置 Python 和 Rclone，界面在原生窗口中打开。初次体验请另建两处临时目录。

本机编译的 ARM64 预览包最低系统为 macOS 26.0，已经在 macOS 26.2 上通过应用与归档校验。该版本使用临时签名，正式分发仍需要 Apple Developer ID 签名及公证。macOS 数据保存在当前用户的 Application Support 中，替换 App 可保留任务、数据库和日志。卸载时退出应用后移除 App，数据可另外清理。

### 获取 GitHub 编译产物

在 [GitHub Actions](https://github.com/vincent-mar/sync-hub/actions/workflows/build-macos.yml) 打开成功的 **Build macOS preview** 运行，点击对应架构的 Artifact 下载 DMG、ZIP 和 SHA-256 文件。GitHub Releases 中的 Assets 是附于某个版本的长期下载文件，待选择并发布该版本后可从 Releases 下载。流程会为 Intel 和 Apple Silicon 各自编译及验收，平台通过后再列入支持范围。

源码预览和完整打包规划分别见[离线原型](../prototype/preview.html)和[发布设计](packaging.md)。

## English

### Desktop preview

Choose the DMG for your architecture. Open it, drag `Sync Hub.app` to a writable Applications folder, and open it in Finder. You can also unpack the ZIP and open the app. The bundle includes Python and Rclone and opens the interface in a native window. Use temporary directories for an initial trial.

The local ARM64 bundle requires macOS 26.0 or newer and was checked on macOS 26.2. It uses ad hoc signing. Public distribution still requires Apple Developer ID signing and notarization. Replacing the app preserves settings, task history, and logs under your user's Application Support directory. To uninstall, quit and remove the app. Data can be removed separately.

### GitHub build downloads

Open a successful **Build macOS preview** run in [GitHub Actions](https://github.com/vincent-mar/sync-hub/actions/workflows/build-macos.yml). Download the artifact for your architecture to get the DMG, ZIP and SHA-256 files. Assets under GitHub Releases are files attached to a published version. The workflow builds and checks Intel and Apple Silicon independently.

See the [offline prototype](../prototype/preview.html) and the [packaging design](packaging.md).
