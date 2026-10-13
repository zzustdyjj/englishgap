# 安卓 App 打包说明（第 7 阶段）

> 状态：**只准备好了外壳，没有打包过，也没有在手机上验证过。** 写这份说明的电脑上没有 Java 和 Android SDK，打不了 APK。
> 下面是在装好工具的电脑上要做的步骤，以及还没解决、需要验证的问题。

## 思路

App 只是“外壳 + 麦克风”：用 Capacitor 把服务器上的网页版装进一个安卓 WebView 里，界面和功能都还是网页版那一套；
模型调用、数据库、整理都在服务器上。网页版改了，App 不用重新打包。

外壳要补的是网页做不到的三件事：

1. 切到别的应用、关掉屏幕时，对话不中断（后台持续录音）
2. 通知栏常驻一条“MindGap 正在对话”（安卓要求后台用麦克风必须有前台服务）
3. 悬浮窗：切到别的应用时，屏幕边上浮着一个小 Iris，点一下回来

## 准备

1. 安装 [Android Studio](https://developer.android.com/studio)（自带 JDK 17 和 Android SDK）
2. 安装 Node.js（这台电脑已经有）
3. 服务器先部署好，能用 `https://` 打开（WebView 里用麦克风必须是 https）

## 打包步骤

```bash
cd mobile
# 1. 把 capacitor.config.json 里的 server.url 改成服务器地址，例如 https://47.96.26.185:8443
npm install
npx cap add android      # 生成 android/ 工程
npx cap sync android
npx cap open android     # 用 Android Studio 打开，连上手机点 Run；或 Build → Build APK
```

## 生成工程后要改的地方

### 1. 权限（android/app/src/main/AndroidManifest.xml）

```xml
<uses-permission android:name="android.permission.RECORD_AUDIO" />
<uses-permission android:name="android.permission.MODIFY_AUDIO_SETTINGS" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE_MICROPHONE" />
<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
<uses-permission android:name="android.permission.WAKE_LOCK" />
<uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />
```

Capacitor 的 WebView 收到网页的麦克风请求（getUserMedia）时，会按 App 有没有 RECORD_AUDIO 权限来放行；
第一次点 Iris 时系统会弹出麦克风授权。

### 2. 前台服务：后台不断

用户点醒 Iris 时启动一个前台服务（类型 microphone），通知栏显示“MindGap 正在对话”；点「结束」时停掉。
可选做法：

- 用现成插件（如 `@capawesome-team/capacitor-android-foreground-service`），网页里点醒 Iris 时调用它；
- 或者自己写一个很小的 Capacitor 插件（Java/Kotlin，一个 Service 类 + 两个方法 start / stop）。

网页这边的接入点已经有：`static/app.js` 里的 `wakeIris()`（醒来）、`endToday()`（结束）、`sleepIris()`。
判断是不是在 App 里：`window.Capacitor?.isNativePlatform()`。

### 3. 悬浮窗

需要自己写原生代码：一个 `WindowManager` 悬浮的小圆（可以直接用 `static/icons/icon-192.png`），
App 切到后台时显示，点一下把 App 拉回前台。需要用户在系统设置里允许“显示在其他应用上层”。

## 需要验证的风险（重要）

1. **WebView 在后台会不会停止录音。** 安卓在 Activity 进入后台时可能暂停 WebView 的脚本和音频采集，
   有前台服务也不一定能保住 WebView 里的 getUserMedia。打包后第一件事就是测：说着话切到别的应用、关屏 1 分钟，回来看这段有没有被识别。
   如果保不住，就要改成**原生录音**：前台服务里用 `AudioRecord` 采集 16kHz 音频，做简单的音量检测（和网页的免按键同一套规则），
   切好的一段一段直接上传到 `/api/conversations/{id}/voice/stream`，回复的语音也在原生里播放。工作量会大不少。
2. **服务器的 IP 证书。** 现在的测试服务器用的是 Let's Encrypt 的短期 IP 证书，安卓 7 以上应该认，但要实测。
3. **耗电。** 后台一直开着麦克风，需要实测一小时耗电多少。

## 以后

- 网页里加上“在 App 里时”的判断：例如 App 里不显示“添加到主屏幕”的提示，醒来时自动启动前台服务。
- 上架或分发：先用 APK 直接装给内部测试的人，不走应用商店。
