# Android 开发环境迁移计划（2026-10-30 已批准执行）

> 用户已回复“执行完整方案”。以下保留原计划和原检查清单；实际进度、差异与未完成项见同日《Android开发环境迁移记录》。

**目标：** 将主要 Android 开发工具和可增长的数据迁到 E 盘，释放 C 盘空间，保持现有工程、签名及开发能力可用。

**方案：** 数据先迁，IDE 后迁；先复制并验证，再切换路径，最后清理 C 盘旧副本。采用官方支持的 SDK、AVD、Gradle 与 Studio 缓存路径配置；旧 SDK 路径保留目录联接兼容现有绝对路径脚本。

**工具：** Windows PowerShell、支持长路径的文件复制/校验工具、现有 Android SDK/Gradle Wrapper、Android Studio 官方安装包。

**需求依据：** 用户于 2026-10-30 要求先盘点、列清单和计划，审核通过才开始迁移。以下目标路径、顺序和范围是执行者建议，尚待用户批准。

## 一、已查到的实际情况

盘点日期：2026-10-30。以下为文件逻辑大小，非精确物理占用；稀疏文件、压缩、后台写入会使实际释放量不同。

| 盘符 | 实际设备 | 可用空间约 | 判断 |
|---|---|---:|---|
| C | HP S700 SATA SSD | 5.3 GiB | 空间紧张，避免迁移时在 C 盘下载和解压大文件 |
| E | KIOXIA EXCERIA G2 NVMe SSD | 92.1 GiB | 推荐迁入，项目也在此盘 |
| F/G/H | 同一块 WD 4TB SATA 机械硬盘的分区 | 分别约 1226 / 748 / 114 GiB | 容量充裕，频繁读写的构建缓存优先放 E |

### 拟迁移清单

| 内容 | 当前路径 | 大小约 | 建议目标 | 执行顺序 |
|---|---|---:|---|---|
| Android SDK 全部内容 | `C:\Users\18029\AppData\Local\Android\Sdk` | 4.490 GiB | `E:\DevTools\Android\Sdk` | 第一项 |
| Gradle 用户目录 | `C:\Users\18029\.gradle` | 0.969 GiB | `E:\DevTools\Android\GradleUserHome` | 第二项 |
| AVD 虚拟设备目录 | `C:\Users\18029\.android\avd` | 0.500 GiB | `E:\DevTools\Android\Avd` | 第三项 |
| Studio 系统缓存与日志 | `C:\Users\18029\AppData\Local\Google\AndroidStudio2026.2.1` | 0.265 GiB | `E:\DevTools\Android\StudioSystem\2026.2.1` | 第四项 |
| Studio 程序本体 | `C:\Program Files\Android\Android Studio` | 3.339 GiB | `E:\DevTools\Android\Studio` | 数据稳定后 |

合计约 **9.56 GiB**。前四项约 **6.22 GiB**；全部完成后，C 盘预计由约 5.3 GiB 回升至约 **15 GiB**。这不是承诺值，最终重新测量。

SDK 内约 2.744 GiB 是系统镜像、1.045 GiB 是模拟器程序，已包含在 SDK 合计中，不能重复相加。采用整体迁移，保留这些组件。

现有 AVD 名称为 `Medium_Phone_API_37.0`，实际目录为 `Medium_Phone.avd`。其配置的用户数据分区上限为 10G，目前扫描到的文件约 0.5 GiB，未来仍可能增长。

Gradle 初次普通路径统计有 6 个文件读取失败，均位于很长的 Gradle 8.11.1 文档路径。执行时必须以长路径方式重新核实并复制，不能把错误静默忽略后删除源目录。

### 已发现的依赖

- `E:\Project\englishgap\mobile\android\local.properties` 明确指定旧 SDK 路径。
- Studio 的 `options\jdk.table.xml` 同样记录了旧 SDK 路径。
- 部分历史交接文档记录了绝对 ADB 路径。不会批量改写历史记录，以 SDK 旧路径联接兼容，并新增迁移记录。
- 本次在 `E:\Project` 和 `E:\qoder` 搜索到的 `local.properties` 只有 englishgap 这一份；这不保证电脑上其他位置没有工程。
- 盘点时有一个来自旧 SDK 的 `adb.exe` 进程；没有检测到 Studio、模拟器或 Java 构建进程。执行前必须重查。
- `ANDROID_HOME`、`ANDROID_AVD_HOME`、`GRADLE_USER_HOME` 等在当前进程、用户和系统层面均未设置。
- 全局 `JAVA_HOME` 指向现有 Adoptium JDK 21，位于 C 盘；本次保持该 JDK 和路径。
- 当前 Studio 用户目录为 `AndroidStudio2026.2.1`，注册安装版本为 2026.2，完整构建号为 `262.9437.185.2621.16467767`。
- Downloads 中本次未发现名称匹配 Android Studio 的安装包；程序本体迁移需要先获取对应官方安装介质。

## 二、方案选择与范围

建议批准“完整迁移，分阶段验收”：先迁约 6.22 GiB 数据，再迁约 3.34 GiB 程序。相比只迁 Studio，本方案同时解决后续镜像、缓存继续占 C 盘的问题。

另一种较小范围方案是只执行前四项，保留 Studio 本体在 C 盘；预计 C 盘回到约 11.5 GiB。用户可以在审核时选择该范围。

### 全局约束

- 审核前只盘点、查资料和写计划；不改环境变量、不停进程、不安装、不移动、不删除。
- 使用当前 SDK、Gradle 8.11.1 和现有 Studio 版本，不借迁移升级依赖、修改镜像或切换 JDK。
- 项目源码、数据库、服务器、手机数据、发布配置不迁移。
- `.android` 根目录保留，只迁 `avd`；`adbkey`、`adbkey.pub`、`debug.keystore` 保留原位。
- `mobile\android\keystore.properties` 和正式签名文件保留原位，内容不打印到日志或计划。
- Studio Roaming 配置目录非常小，保留原位，并备份其设置；只迁大体积 Local 系统目录。
- 新增环境变量优先采用当前用户范围；不改其他用户配置。
- 执行前复查目标路径是否存在且用途一致；已有内容不得盲目覆盖。
- 每次源目录清理前核实绝对路径、是否为联接及目标归属。不要递归删除联接目标。
- 不使用 `robocopy /MIR` 或直接跨盘剪切。复制返回码、失败清单必须检查。

## 三、需要防范的五类实际问题

| 问题 | 对应检查和处理 |
|---|---|
| 旧终端、其他工程仍用旧 SDK 路径 | 更新新配置，并为旧 SDK 路径建立目录联接；分别验证新旧 ADB 路径 |
| Gradle 长路径或锁定文件漏复制 | 长路径重新扫描；退出相关构建进程；核对清单和内容；有未解释错误不删源 |
| AVD 索引、镜像或快照引用旧位置 | 修正迁入的 `.ini` 路径；检查绝对引用；保留数据盘；实际启动一次，不使用 wipe-data |
| 迁移导致构建 JDK 或签名改变 | 记录并复核 JDK、Wrapper 和 APK 签名指纹；不改签名来源 |
| Studio 重装后启动入口、版本或配置丢失 | 同版本安装、备份配置和原程序、更新快捷方式；无法取得同版本介质时停在数据迁移完成阶段 |

## 四、执行任务与验收

### 任务 1：保存基线并准备目标目录

- [ ] 重测 C/E 空间，复查相关进程和目录大小；E 盘保留至少 25 GiB 可用容量供本次副本、备份、安装介质和构建使用。
- [ ] 记录 SDK 组件、Studio 完整构建号、Gradle Wrapper、JDK、当前 APK 签名指纹（有已有 APK 时）。此时不做会大量写入 C 盘的全量构建。
- [ ] 将路径配置、环境变量、Studio Roaming 设置、原始 AVD 索引备份到 `E:\DevTools\Android\MigrationBackup\2026-10-30`。正式签名文件不改动；涉及敏感配置的备份只在本机保存，不进 Git。
- [ ] 建立目标目录、迁移日志和校验清单。Studio 安装介质下载到 E 盘。
- [ ] 准备复制前正常关闭 Studio 和模拟器、停止 Gradle daemon；记录 ADB 会话后停止现有 ADB server。此时手机调试连接会短暂中断。

验收：基线和备份可读；停止的是已确认的 Android 相关进程；目标目录无冲突。

### 任务 2：迁移 SDK

- [ ] 复制完整 SDK 至 `E:\DevTools\Android\Sdk`，包括 licenses 和已装系统镜像；保留原目录。
- [ ] 比对文件清单、大小和内容哈希；异常逐一记录并解决。
- [ ] 设置用户级 `ANDROID_HOME=E:\DevTools\Android\Sdk`；不新增已弃用的 `ANDROID_SDK_ROOT`。PATH 按现状增补/替换 platform-tools，保持其他项目顺序。
- [ ] 修改 englishgap 的 `local.properties`，在 Studio 中更新 SDK Location，复核 SDK 注册路径。
- [ ] 显式使用新路径验证 `adb version`、SDK 的 build-tools/platforms/system-images 可读。尚未清理旧副本前，不把“能构建”当作完全切换成功的证据。
- [ ] 完成复制校验后，将旧 SDK 原目录改名为同父目录下的 `Sdk.pre-migration-20261030`；在原 `Sdk` 路径创建指向 E 盘新 SDK 的目录联接。复核联接目标，以及新旧路径运行 ADB 的一致性。
- [ ] 相关验收通过后删除已核对的 C 盘 `Sdk.pre-migration-20261030`，真正释放空间。旧路径联接只占少量元数据，数据留在 E 盘。

验收：新 SDK 可用；原绝对路径兼容；复制无未解释差异；C 盘空间增加。

### 任务 3：迁移 Gradle、AVD 和 Studio 系统目录

- [ ] 停止相关进程后复制 `.gradle` 到 `GradleUserHome`，含配置和 wrapper。以支持长路径的方式处理前述 6 个文件；记录动态锁/日志差异，不以宽泛排除掩盖复制失败。
- [ ] 设置用户级 `GRADLE_USER_HOME=E:\DevTools\Android\GradleUserHome`，同步 Studio 的 Gradle 用户目录设置。当前终端显式设置同样变量，新启动的 Studio/终端再继承用户环境。
- [ ] 运行 `gradlew.bat --version`，确认 Wrapper 仍为现有版本，未改动原下载镜像或 JDK。
- [ ] 复制 `avd` 到新目录，设置 `ANDROID_AVD_HOME=E:\DevTools\Android\Avd`。修正迁入 `.ini` 的绝对 `path`；处理不再适用的 `path.rel`，检查设备配置中的旧绝对引用，保留数据盘和快照文件。
- [ ] 用新 SDK 的 `emulator.exe -list-avds` 确认设备可见，再实际启动一次，确认镜像找到、ADB 能识别、设备能完成启动。若快照不兼容，尝试不加载/不保存快照的冷启动，不清空用户数据。
- [ ] Studio 关闭时复制 Local 系统目录到 `StudioSystem\2026.2.1`；在保留的 Roaming `idea.properties` 中配置 `idea.system.path=E:/DevTools/Android/StudioSystem/2026.2.1`，复核日志也未继续写回旧大目录，必要时明确配置 `idea.log.path`。
- [ ] Studio 重启后确认设置保留、工程可打开、缓存和日志写入 E 盘。
- [ ] 完成各自校验与运行验收，再逐项清理旧 Gradle、旧 AVD、旧 Studio Local 系统副本。删除范围严格限定到表格中的目录，不删除 `.android`、Google 或 AppData 父目录。

验收：工具新进程使用新配置；模拟器可启动；缓存继续写入 E 盘；C 盘旧目录没有大规模重建。

### 任务 4：迁移 Studio 程序本体

- [ ] 从官方获取与现有完整版本相符的安装包，保存到 E 盘并验证数字签名。备份原程序目录和快捷方式指向。
- [ ] 通过正式卸载/安装流程把程序装到 `E:\DevTools\Android\Studio`；卸载时保留设置和 SDK。不要把程序文件剪走后留下失效卸载记录。
- [ ] 如果无法取得同版本介质，保留 C 盘原 Studio；报告“数据已迁、程序暂留”，不擅自升级或强行卸载。这一分支预计先释放约 6.22 GiB。
- [ ] 安装后恢复/确认原设置、SDK、Gradle 目录；修正开始菜单、桌面和固定入口。检查 IDE JBR/Gradle JDK 是否指向新的预期位置，保持实际使用的 JDK 版本。
- [ ] 启动新位置 Studio，打开现有工程，确认同步和构建入口正常。

验收：启动的是 E 盘程序，版本符合约定；配置保留；卸载和更新入口有效；旧 C 盘程序不再占用大体积。

### 任务 5：做一次构建、核对结果并交付

- [ ] 在新环境下用项目原 Wrapper 执行一次 `:app:assembleDebug`。优先 `--offline`，缺少已有依赖时才按原配置联网，不改依赖版本。
- [ ] 若构建暴露原工程已有错误，区分工程问题与路径迁移问题，不为了通过而修改产品逻辑。
- [ ] 使用迁移后的 `apksigner` 检查产物签名，与现有正式签名配置/基线核对；不需要安装或卸载手机 App。
- [ ] 用新 ADB 确认 server 和 `devices` 命令可用。没有手机连接时，只标记“手机连接待验证”，不虚报实机通过。
- [ ] 重开 Studio/终端验证配置持久化，检查旧 C 盘数据路径未持续增长，记录最终 C/E 可用空间及实际释放量。
- [ ] 输出迁移结果：成功项、保留项、备份位置、新旧路径、验证结果和未完成项。备份暂留 E 盘，后续不自动清理。

## 五、回退办法

某阶段失败就停止该阶段清理，不连带推进后续任务。

- 清理 C 盘旧副本前：还原该阶段的环境变量/配置，指回原目录即可。SDK 联接已建立时，先只移除联接本身，再恢复原目录名。
- 清理旧副本后：从 E 盘新副本或迁移备份恢复到原位置，再还原配置；先检查 C 盘足够容纳恢复内容。回退同样需要空间，不能假设永远足够。
- Studio 重装失败：保留原程序备份及官方介质；优先恢复同版本安装和原配置，不采用删除项目、SDK 或签名文件的方式修复。
- AVD 失败：保留原数据和索引备份，恢复原路径；不使用 `-wipe-data`，不删除虚拟设备解决问题。

## 六、此次审核的具体内容

推荐批准：**迁入 E 盘上述路径；执行完整五项任务；每项复制与验证成功后清理相应 C 盘旧副本；保留旧 SDK 路径联接；同版本 Studio 介质无法取得时只完成数据迁移；备份保留在 E 盘。**

当前状态：只完成盘点、官方资料核对和本计划。没有迁移、卸载、删除、改环境变量或停止 ADB。

## 官方依据

- [Android Studio 配置：复制 SDK、更改 SDK Location、设置系统缓存位置](https://developer.android.com/studio/intro/studio-config)
- [Android 工具环境变量：ANDROID_HOME 与 ANDROID_AVD_HOME](https://developer.android.com/tools/variables)
- [Gradle 用户目录及 GRADLE_USER_HOME](https://docs.gradle.org/current/userguide/directory_layout.html)

参考文档只用于路径配置方法，不代表要升级到网页所述的最新工具版本。
