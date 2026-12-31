package com.obliphur.oit.ui

import android.Manifest
import android.content.Intent
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.Comm
import com.obliphur.oit.core.I18n
import com.obliphur.oit.core.SidebarOrder
import com.obliphur.oit.core.tr
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val app get() = OitApp.instance
    private val pageRequest = MutableStateFlow<String?>(null)

    private val vpnLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        asking = false
        app.applyNet(true)
        if (firstRun.isNotEmpty()) nextFirstRun() else askBattery()   // VPN 问完了再问电池优化
    }
    private val notifLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        asking = false
        // 通知权限问完了再问 VPN, 一次只弹一个系统窗口
        if (firstRun.isNotEmpty()) nextFirstRun() else ensureVpn()
    }
    /** 第一次打开时依次打开的系统设置页 (电池优化, 精确闹钟, 使用情况访问 ……): 从设置页回来再问下一项. */
    private val settingsLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        asking = false
        nextFirstRun()
    }
    // ---- 合约录像 (MECHANICS 18.8): 摄像头 / 麦克风权限, 录屏授权 ----
    private val recPermLauncher = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        asking = false
    }
    private val projLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        asking = false
        if (r.resultCode == RESULT_OK && r.data != null) app.recProjection = r.resultCode to r.data!!
        else recProjCooldown = System.currentTimeMillis() + 60_000   // 拒绝了: 一分钟内不再弹
    }
    private var recProjCooldown = 0L

    /** 界面在前台时补齐录像需要的权限 / 授权 (RecordManager 发现缺了什么就置位 needPerms / needProjection). */
    fun ensureRecordConsent() {
        if (asking) return
        val rm = app.recordManager
        if (rm.needPerms) {
            val need = buildList {
                if (rm.needCamera) add(Manifest.permission.CAMERA)
            }.filter { checkSelfPermission(it) != android.content.pm.PackageManager.PERMISSION_GRANTED }
            if (need.isNotEmpty()) { asking = true; recPermLauncher.launch(need.toTypedArray()); return }
        }
        if (rm.needProjection && app.recProjection == null && System.currentTimeMillis() >= recProjCooldown) {
            val mpm = getSystemService(android.media.projection.MediaProjectionManager::class.java)
            asking = true; projLauncher.launch(mpm.createScreenCaptureIntent())
        }
    }

    /** 第一次打开时还没问的权限; 每一项返回 true = 打开了系统窗口 / 设置页, 等它回来. */
    private val firstRun = ArrayDeque<() -> Boolean>()
    /** 正在等系统的权限窗口 (同时弹两个系统窗口在部分手机上会卡住界面). */
    private var asking = false
    /** 这次打开界面时用的主题. */
    var uiTheme = "serene"
        private set

    /** 重启界面 (改了主题之后). */
    fun restartUi() {
        uiTheme = app.core.settings.str("THEME")
        recreate()
    }
    private var flowStarted = false

    fun requestVpn() {
        val i = VpnService.prepare(this)
        if (i != null) {
            asking = true
            vpnLauncher.launch(i)
        } else app.applyNet(true)
    }

    /**
     * 第一次打开: 欢迎窗口关掉之后再依次问通知权限和 VPN 权限 (由 Root 在欢迎窗口关掉后调用).
     * 之后每次从后台回到 OIT 也调用 ensureVpn().
     */
    fun startPermissionFlow() {
        if (flowStarted || asking) return
        flowStarted = true
        if (startFirstRun()) return
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            asking = true
            notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else ensureVpn()
    }

    /** 记下"第一次打开时的权限已经问过了"; 放在数据目录里, 重置 (删除全部数据) 后会再问一遍. */
    private val firstRunFlag get() = java.io.File(filesDir, "data/permissions_asked")

    /**
     * 第一次打开 (欢迎窗口关掉之后): 把需要的权限一项一项都问一遍, 一次只弹一个系统窗口 / 设置页 (MECHANICS 14.1).
     * 已经有的跳过; 用户在设置页里不给也照样问下一项. 返回 false = 不是第一次, 走平时的流程.
     */
    private fun startFirstRun(): Boolean {
        val flag = firstRunFlag
        if (flag.exists()) return false
        val pkg = android.net.Uri.parse("package:$packageName")
        fun settings(i: Intent): Boolean = try {
            asking = true
            settingsLauncher.launch(i)
            true
        } catch (_: Exception) {
            asking = false
            false                       // 这台手机没有这个设置页: 跳过
        }
        firstRun.clear()
        // 通知
        firstRun.add {
            if (Build.VERSION.SDK_INT >= 33 &&
                checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                asking = true
                notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                true
            } else false
        }
        // 全屏通知（闹钟响铃时点亮屏幕，Android 14+ 需手动授权）
        if (Build.VERSION.SDK_INT >= 34) {
            firstRun.add {
                val nm = getSystemService(android.app.NotificationManager::class.java)
                if (nm.canUseFullScreenIntent()) false
                else settings(Intent(android.provider.Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, pkg))
            }
        }
        // VPN (断网)
        firstRun.add {
            if (app.core.vpnPlan() == com.obliphur.oit.core.VpnPlan.None) false
            else VpnService.prepare(this)?.let { i ->
                asking = true
                vpnLauncher.launch(i)
                true
            } ?: run {
                app.applyNet(true)
                false
            }
        }
        // 不受电池优化限制 (后台 / 熄屏时计时, 断网, 同步照常)
        firstRun.add {
            batteryAsked = true
            if (com.obliphur.oit.service.Background.batteryIgnored(this)) false
            else settings(Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, pkg))
        }
        // 精确闹钟 (整点提醒, 联网时间到, 休息结束 准时)
        firstRun.add {
            if (Build.VERSION.SDK_INT < 31 ||
                getSystemService(android.app.AlarmManager::class.java).canScheduleExactAlarms()) false
            else settings(Intent(android.provider.Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, pkg))
        }
        // 使用情况访问 (应用使用时间统计, 锁定应用)
        firstRun.add {
            if (com.obliphur.oit.service.AppUsage.permitted(this)) false
            else settings(Intent(android.provider.Settings.ACTION_USAGE_ACCESS_SETTINGS))
        }
        // 显示在其他应用上层 (锁定应用的盖层)
        firstRun.add {
            if (com.obliphur.oit.service.AppLock.canOverlay(this)) false
            else settings(Intent(android.provider.Settings.ACTION_MANAGE_OVERLAY_PERMISSION, pkg))
        }
        // 安装未知应用 (自动更新, 其他设备发来的安装包)
        firstRun.add {
            if (packageManager.canRequestPackageInstalls()) false
            else settings(Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, pkg))
        }
        // 手机厂商自己的 自启动 / 后台运行 (查不到有没有打开; 只在有这一页的手机上打开一次)
        firstRun.add {
            if (com.obliphur.oit.service.Background.hasOemPage(this)) {
                app.core.toast(tr("请允许 OIT 自启动 / 后台运行, 否则在后台或熄屏时可能被系统暂停."), "info")
                com.obliphur.oit.service.Background.openOem(this)
            }
            false
        }
        nextFirstRun()
        return true
    }

    private fun nextFirstRun() {
        while (!asking) {
            val step = firstRun.removeFirstOrNull()
            if (step == null) {
                runCatching { firstRunFlag.parentFile?.mkdirs(); firstRunFlag.writeText(java.time.LocalDateTime.now().toString()) }
                return
            }
            if (runCatching { step() }.getOrDefault(false)) return
        }
    }

    /** VPN 被别的 VPN 应用顶掉或停了: 重新申请 / 重新打开. */
    private fun ensureVpn() {
        if (asking) return
        if (app.core.vpnPlan() == com.obliphur.oit.core.VpnPlan.None) return
        if (VpnService.prepare(this) != null) requestVpn()
        else {
            if (com.obliphur.oit.service.OitVpnService.instance == null || com.obliphur.oit.service.OitVpnService.plan == null) app.applyNet(true)
            askBattery()
        }
    }

    /** 申请不受电池优化限制: 熄屏后系统也不会停掉 OIT (计时, 同步, 断网照常). 每次启动最多问一次. */
    private fun askBattery() {
        if (batteryAsked || asking) return
        batteryAsked = true
        val pm = getSystemService(android.os.PowerManager::class.java)
        if (pm.isIgnoringBatteryOptimizations(packageName)) return
        runCatching {
            startActivity(Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                android.net.Uri.parse("package:$packageName")))
        }
    }

    private var remotePhotoFile: java.io.File? = null
    private var remotePhotoReqId: String = ""
    private val remotePhotoLauncher = registerForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val file = remotePhotoFile
        val reqId = remotePhotoReqId
        remotePhotoFile = null
        remotePhotoReqId = ""
        val cb = takePendingRemotePhotoCb(reqId)
        cancelRemotePhotoNotification(this, reqId)
        if (ok && file != null && file.isFile) {
            Thread {
                try {
                    val raw = file.readBytes()
                    // 回传前压 JPEG q88（最长边 ≤ 2560px），降低局域网传输体积与内存压力
                    val compressed = try {
                        com.obliphur.oit.ai.compressJpeg(raw, maxEdge = 2560, quality = 88)
                    } catch (_: Exception) {
                        raw
                    }
                    cb?.invoke(compressed, "")
                } catch (e: Exception) {
                    cb?.invoke(null, e.message ?: "读取照片失败")
                } finally {
                    file.delete()
                }
            }.apply { isDaemon = true; start() }
        } else {
            file?.delete()
            cb?.invoke(null, "已取消拍照")
        }
    }

    private fun launchRemoteCamera(reqId: String = pendingRemotePhotoReqId) {
        if (reqId.isEmpty() || reqId != pendingRemotePhotoReqId) return
        try {
            val dir = java.io.File(cacheDir, "comm_camera").apply { mkdirs() }
            val file = java.io.File(dir, "remote-${java.util.UUID.randomUUID()}.jpg")
            val uri = androidx.core.content.FileProvider.getUriForFile(this, "${packageName}.files", file)
            remotePhotoFile = file
            remotePhotoReqId = reqId
            remotePhotoLauncher.launch(uri)
        } catch (e: Exception) {
            remotePhotoFile = null
            remotePhotoReqId = ""
            takePendingRemotePhotoCb(reqId)?.invoke(null, e.message ?: "无法打开系统相机")
        }
    }

    companion object {
        /** 这次启动已经问过电池优化了. */
        private var batteryAsked = false
        /** 此刻开着的界面 (别的设备请本机重新启动 OIT 时重新载入它, MECHANICS 15.3). */
        @Volatile var current: MainActivity? = null
        private val remotePhotoLock = Any()
        @Volatile private var pendingRemotePhotoCb: ((ByteArray?, String) -> Unit)? = null
        @Volatile private var pendingRemotePhotoReqId: String = ""

        private const val KEY_REMOTE_PHOTO_PATH = "remote_photo_path"
        private const val KEY_REMOTE_PHOTO_REQ_ID = "remote_photo_req_id"
        private const val REMOTE_PHOTO_CHANNEL_ID = "oit_remote_photo"
        private const val REMOTE_PHOTO_NOTIFY_ID = 44091

        private fun takePendingRemotePhotoCb(reqId: String): ((ByteArray?, String) -> Unit)? =
            synchronized(remotePhotoLock) {
                if (reqId.isNotEmpty() && reqId != pendingRemotePhotoReqId) return null
                val cb = pendingRemotePhotoCb
                pendingRemotePhotoCb = null
                pendingRemotePhotoReqId = ""
                cb
            }

        private fun showRemotePhotoNotification(ctx: android.content.Context, who: String, reqId: String) {
            runCatching {
                val nm = ctx.getSystemService(android.content.Context.NOTIFICATION_SERVICE) as android.app.NotificationManager
                if (Build.VERSION.SDK_INT >= 26) {
                    val ch = android.app.NotificationChannel(
                        REMOTE_PHOTO_CHANNEL_ID,
                        "远程拍照请求",
                        android.app.NotificationManager.IMPORTANCE_HIGH,
                    ).apply {
                        description = "电脑端请求手机拍摄作答图片"
                        enableVibration(true)
                    }
                    nm.createNotificationChannel(ch)
                }
                val tapIntent = Intent(ctx, MainActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    putExtra("remote_photo", true)
                    putExtra(KEY_REMOTE_PHOTO_REQ_ID, reqId)
                }
                val flags = android.app.PendingIntent.FLAG_UPDATE_CURRENT or
                    (if (Build.VERSION.SDK_INT >= 23) android.app.PendingIntent.FLAG_IMMUTABLE else 0)
                val pi = android.app.PendingIntent.getActivity(ctx, REMOTE_PHOTO_NOTIFY_ID, tapIntent, flags)
                val builder = if (Build.VERSION.SDK_INT >= 26) {
                    android.app.Notification.Builder(ctx, REMOTE_PHOTO_CHANNEL_ID)
                } else {
                    @Suppress("DEPRECATION")
                    android.app.Notification.Builder(ctx).setPriority(android.app.Notification.PRIORITY_HIGH)
                }
                val notif = builder
                    .setSmallIcon(android.R.drawable.ic_menu_camera)
                    .setContentTitle("来自 $who 的拍照请求")
                    .setContentText("点击打开相机拍摄作答图片")
                    .setContentIntent(pi)
                    .setAutoCancel(true)
                    .build()
                nm.notify(REMOTE_PHOTO_NOTIFY_ID, notif)
            }
        }

        private fun cancelRemotePhotoNotification(ctx: android.content.Context, reqId: String = "") {
            if (reqId.isNotEmpty() && synchronized(remotePhotoLock) {
                    pendingRemotePhotoReqId.isNotEmpty() && pendingRemotePhotoReqId != reqId
                }
            ) return
            runCatching {
                val nm = ctx.getSystemService(android.content.Context.NOTIFICATION_SERVICE) as android.app.NotificationManager
                nm.cancel(REMOTE_PHOTO_NOTIFY_ID)
            }
        }

        /** 取消待拍请求及对应通知（仅当 reqId 为空或与当前待拍 reqId 一致时生效）。 */
        fun cancelRemotePhotoRequest(ctx: android.content.Context, reqId: String = "") {
            val cb = takePendingRemotePhotoCb(reqId)
            cancelRemotePhotoNotification(ctx, reqId)
            cb?.invoke(null, "拍照请求已取消")
        }

        /**
         * 发起远程拍照请求：
         * - 使用 `request_id` 防止并发请求相互覆盖或旧回调误清当前状态；
         * - 若当前处于前台则直接唤起系统相机，返回 `"launched"`；
         * - 若处于后台且无悬浮窗权限，发送高优先级通知并返回 `"waiting_user_tap"`；
         * - 失败返回 `"error"`。
         */
        fun requestRemotePhoto(
            ctx: android.content.Context,
            who: String,
            requestId: String = "",
            cb: (ByteArray?, String) -> Unit,
        ): String {
            val reqId = requestId.ifBlank { java.util.UUID.randomUUID().toString() }
            val prevCb: ((ByteArray?, String) -> Unit)?
            synchronized(remotePhotoLock) {
                prevCb = pendingRemotePhotoCb
                pendingRemotePhotoCb = cb
                pendingRemotePhotoReqId = reqId
            }
            prevCb?.invoke(null, "被新的远程拍照请求覆盖")

            val act = current
            if (act != null && act.isResumedNow && !act.isFinishing && !act.isDestroyed) {
                act.runOnUiThread {
                    if (pendingRemotePhotoReqId == reqId) {
                        OitApp.instance.core.toast("来自 $who 的拍照请求", "info")
                        act.launchRemoteCamera(reqId)
                    }
                }
                return "launched"
            }
            // 后台无悬浮窗权限时 Android 10+ 会拦截后台拉起 Activity：发高优先级通知并返回 waiting_user_tap
            if (Build.VERSION.SDK_INT >= 29 && !com.obliphur.oit.service.AppLock.canOverlay(ctx)) {
                showRemotePhotoNotification(ctx, who, reqId)
                return "waiting_user_tap"
            }
            return try {
                val i = Intent(ctx, MainActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    putExtra("remote_photo", true)
                    putExtra(KEY_REMOTE_PHOTO_REQ_ID, reqId)
                }
                ctx.startActivity(i)
                "launched"
            } catch (_: Exception) {
                showRemotePhotoNotification(ctx, who, reqId)
                "waiting_user_tap"
            }
        }
    }

    override fun onRestart() {
        super.onRestart()
        // 从后台回到 OIT (再次打开): 断网用的 VPN 不在了就重新启动
        if (flowStarted) ensureVpn()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        remotePhotoFile?.absolutePath?.let { outState.putString(KEY_REMOTE_PHOTO_PATH, it) }
        if (remotePhotoReqId.isNotEmpty()) outState.putString(KEY_REMOTE_PHOTO_REQ_ID, remotePhotoReqId)
        super.onSaveInstanceState(outState)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        savedInstanceState?.getString(KEY_REMOTE_PHOTO_PATH)?.takeIf { it.isNotEmpty() }?.let {
            remotePhotoFile = java.io.File(it)
        }
        savedInstanceState?.getString(KEY_REMOTE_PHOTO_REQ_ID)?.takeIf { it.isNotEmpty() }?.let {
            remotePhotoReqId = it
        }
        current = this
        com.obliphur.oit.service.CoreService.start(this)
        // 每次打开应用时检查更新 (MECHANICS 16)
        if (savedInstanceState == null) app.checkUpdateOnOpen()
        pageRequest.value = intent?.getStringExtra("page")
        // 界面主题在打开界面时定下来, 改了要重启才生效 (MECHANICS 14.8)
        uiTheme = app.core.settings.str("THEME")
        setContent { Root(this, pageRequest) }
        if (intent?.getBooleanExtra("remote_photo", false) == true) {
            val reqId = intent.getStringExtra(KEY_REMOTE_PHOTO_REQ_ID).orEmpty().ifEmpty { pendingRemotePhotoReqId }
            intent.removeExtra("remote_photo")
            intent.removeExtra(KEY_REMOTE_PHOTO_REQ_ID)
            if (reqId.isNotEmpty() && reqId == pendingRemotePhotoReqId && pendingRemotePhotoCb != null) {
                cancelRemotePhotoNotification(this, reqId)
                window.decorView.post { launchRemoteCamera(reqId) }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        intent.getStringExtra("page")?.let { pageRequest.value = it }
        if (intent.getBooleanExtra("remote_photo", false)) {
            val reqId = intent.getStringExtra(KEY_REMOTE_PHOTO_REQ_ID).orEmpty().ifEmpty { pendingRemotePhotoReqId }
            intent.removeExtra("remote_photo")
            intent.removeExtra(KEY_REMOTE_PHOTO_REQ_ID)
            if (reqId.isNotEmpty() && reqId == pendingRemotePhotoReqId && pendingRemotePhotoCb != null) {
                cancelRemotePhotoNotification(this, reqId)
                launchRemoteCamera(reqId)
            }
        }
    }

    /** 有人在操作本机 (设备同步: 整点提示音只在最后操作的设备上响). */
    override fun onUserInteraction() {
        super.onUserInteraction()
        app.core.lastOp = System.currentTimeMillis()
    }

    /** 所有页面都藏起状态栏 (从顶部下滑时临时出现), 和指令页 / 合约页原来的做法一样 (MECHANICS 14.8).
     *  切页 / 回到前台 / 窗口拿到焦点时都再设一遍, 免得某次"隐藏"在窗口没有焦点时被系统吞掉. */
    fun syncStatusBar() {
        val bars = androidx.core.view.WindowCompat.getInsetsController(window, window.decorView)
        bars.systemBarsBehavior = androidx.core.view.WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        bars.hide(androidx.core.view.WindowInsetsCompat.Type.statusBars())
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) syncStatusBar()
    }

    @Volatile private var isResumedNow = false

    override fun onResume() {
        super.onResume()
        isResumedNow = true
        app.foreground = true
        syncStatusBar()
        app.core.uiForeground = true
        if (app.core.comm.viewing) {
            app.core.comm.setViewing(true) // 回到沟通页面时清掉后台期间累积的未读数。
            com.obliphur.oit.service.Notifier.clearComm(this)
        }
        // 前台服务没在运行 (进程是在后台被拉起来的, 当时不允许启动): 趁界面在前台补上, 离开后 OIT 才不会被暂停
        com.obliphur.oit.service.CoreService.start(this)
        app.core.tick()
        app.core.changed()          // 回到前台: 权限 / 系统设置可能变了, 刷新横幅和各页状态 (tick 现在只发按秒刷新)
        app.recordManager.tick(); ensureRecordConsent()
        if (app.updateRetry && app.core.settings.bool("UPDATE_CHECK")) {
            app.updateRetry = false
            app.checkUpdate(auto = true)
        }
    }

    override fun onDestroy() {
        // 用户自己退出了 OIT (不是转屏之类): 指令 X 的输入框第三段要写今天的这些时刻
        if (isFinishing && !isChangingConfigurations) runCatching { app.core.prescript.noteClose() }
        if (current === this) current = null
        super.onDestroy()
    }

    override fun onPause() {
        isResumedNow = false
        app.foreground = false
        app.core.uiForeground = false
        runCatching { app.core.prescript.pageChanged() }     // 指令 V: 退到后台就作废
        com.obliphur.oit.service.CoreService.start(this)
        // 快照交给常驻写入线程，熄屏时不能在主线程等待 fsync。
        app.core.saveAll()
        super.onPause()
    }
}

val PAGES = listOf(
    "timer" to "⏱  计时器", "net" to "🌐  联网", "log" to "📝  整点记录",
    "stats" to "📊  统计", "course" to "🎓  课程", "contract" to "⚔  合约", "settings" to "⚙  设置",
    "comm" to "💬  沟通",
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Root(act: MainActivity, pageRequest: MutableStateFlow<String?>) {
    val app = OitApp.instance
    val version by app.version.collectAsState()
    // 不在这里读 value (否则根界面每秒都要重组一遍); 只把 State 交给需要按秒刷新的界面自己读.
    val redrawState = app.redraw.collectAsState()
    val notices by app.notices.collectAsState()
    val core = remember(version) { app.core }
    val theme = act.uiTheme
    I18n.noIcons = theme == "urban_will"          // 都市之意不画图标, 也不显示风味文本
    I18n.noFlavor = theme == "urban_will"
    val fs = core.settings.str("FONT_SCALE").toFloatOrNull() ?: 1f
    var page by rememberSaveable { mutableStateOf("timer") }
    // 指令是都市之意主题独占的页面, 放在所有页面的第一位 (MECHANICS 22)
    val pages = if (theme == "urban_will") listOf("prescript" to "📜  指令") + PAGES else PAGES
    var prescriptBack by rememberSaveable { mutableStateOf("timer") }
    var settingsTab by rememberSaveable { mutableStateOf("basic") }
    val inToolbox = page == "settings" && (settingsTab == "toolbox" || settingsTab == "orchestra")
    var statsTab by rememberSaveable { mutableStateOf("overview") }
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var snackKind by remember { mutableStateOf("info") }
    val req by pageRequest.collectAsState()
    // 还没有用户名: 先填写 (MECHANICS 1.1), 填好之前不显示其他提示窗
    var needName by remember { mutableStateOf(core.username.isEmpty()) }
    // share data: (打开着, 分享着的页面, 看谁的数据); 页面下方有聊天悬浮窗, 数据页上可以看 AI 的数据
    var shareUi by remember { mutableStateOf(Triple(false, "", "me")) }
    LaunchedEffect(act) {
        act.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                Triple(core.comm.shareOn(), core.comm.sharePage(), core.comm.shareView()).let { if (it != shareUi) shareUi = it }
                kotlinx.coroutines.delay(250)
            }
        }
    }

    fun go(p: String) {
        val parts = p.split(":")
        // 合约 · 黑雾 (软规则): 要切到计时器以外的页面记一次, 一个钟点里满 50 次算一次违反 (MECHANICS 18.3)
        if (parts[0] != page && parts[0] != "timer") core.fogSwitch()
        // 黑雾: 无法打开设置 (成就页在设置里)
        if (parts[0] in setOf("settings", "ach") && core.contract.fog()) {
            core.toast(tr("黑雾笼罩: 合约期间无法打开设置."), "warn"); return
        }
        if (parts[0] == "prescript" && page != "prescript") prescriptBack = page
        if (core.jointPick && parts[0] != "contract") core.jointPickCancel()          // 联合行动选词条时去了别的页面: 取消
        // 导航收集器长期存活，按当前子页判断，避免返回设置时误入上一次的远程会话。
        if (settingsTab == "toolbox" || settingsTab == "orchestra") settingsTab = "basic"
        page = parts[0]
        if (parts.size > 1) {
            if (parts[0] == "settings") settingsTab = parts[1]
            else if (parts[0] == "stats") statsTab = parts[1]
        }
    }
    LaunchedEffect(req) { req?.let { go(it); pageRequest.value = null } }
    // 都市之意的像素字体: 全局主题、任意单页主题或合约页主题选了都市之意都要这个字体
    val anyUrban = theme == "urban_will" || core.settings.str("CONTRACT_THEME") == "urban" ||
        listOf("timer", "net", "log", "cal", "stats", "course", "settings", "comm", "reset", "prescript")
            .any { core.settings.pageTheme(it) == "urban_will" }
    LaunchedEffect(anyUrban) {
        if (!anyUrban) return@LaunchedEffect
        if (!PixelFont.present(act)) core.toast(tr("正在下载像素字体 (5 MB)…"), "info")
        var failed = false
        while (!PixelFont.ensure(act)) {
            if (!failed) core.toast(tr("像素字体没有下载下来, 稍后自动重试."), "warn")
            failed = true
            kotlinx.coroutines.delay(60_000)
        }
        if (failed) core.toast(tr("像素字体已下载."), "success")
    }
    // 合约页总是横屏显示, 离开后恢复 (MECHANICS 18.6)
    // 合约页也藏起状态栏 (从顶部下滑时临时出现), 让整页在一屏里显示得大一些
    LaunchedEffect(page) {
        core.currentPage = page
        core.comm.sharePageChanged(page)                      // share data 打开着: 开始 / 暂停 / 结束分享 (回到沟通 = 结束并总结)
        core.notePrescriptPage(page == "prescript")           // 进入 / 退出指令页: 马上同步, 其他设备跟着 (MECHANICS 22.8)
        runCatching { core.prescript.pageChanged() }          // 指令 V 要一直停在指令页, VI 要连续停在统计页
        act.requestedOrientation = if (page == "contract") android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        else android.content.pm.ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        act.syncStatusBar()
    }
    LaunchedEffect(Unit) { app.navRequests.collect { go(it) } }
    // 手机上退出应用 / 收入后台 (熄屏不算) 视为退出指令页, 回到计时器页 (MECHANICS 22.8)
    androidx.compose.runtime.DisposableEffect(act) {
        val obs = androidx.lifecycle.LifecycleEventObserver { _, e ->
            if (e == androidx.lifecycle.Lifecycle.Event.ON_STOP && core.currentPage == "prescript") {
                val interactive = act.getSystemService(android.os.PowerManager::class.java)?.isInteractive != false
                if (interactive) {
                    core.notePrescriptPage(false)
                    core.currentPage = "timer"
                    page = "timer"
                }
            }
        }
        act.lifecycle.addObserver(obs)
        onDispose { act.lifecycle.removeObserver(obs) }
    }
    // 合约录像 (MECHANICS 18.8): 界面在前台时, 若合约要录像却缺权限 / 录屏授权, 隔一会儿看一次, 需要就弹窗
    LaunchedEffect(act) {
        act.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (true) {
                if (app.recordManager.needPerms || app.recordManager.needProjection) act.ensureRecordConsent()
                kotlinx.coroutines.delay(1500)
            }
        }
    }
    // 填好用户名, 欢迎窗口也关掉之后 (或者本来就没有) 再依次申请权限
    val welcomeDone = !needName && notices.none { it.tag == "welcome" }
    LaunchedEffect(welcomeDone) {
        if (welcomeDone) act.startPermissionFlow()
    }
    LaunchedEffect(Unit) {
        app.toasts.collect {
            snackKind = it.kind
            launch { snack.showSnackbar(it.text, duration = if (it.long) SnackbarDuration.Long else SnackbarDuration.Short) }
        }
    }

    // 换主题 / 字号时和电脑版一样盖一层加载页, 界面在它后面换好 (MECHANICS 11)
    val look = "$fs"
    var shownLook by remember { mutableStateOf(look) }
    var reloading by remember { mutableStateOf(false) }
    LaunchedEffect(look) {
        if (look != shownLook) {
            reloading = true
            kotlinx.coroutines.delay(700)
            shownLook = look
            reloading = false
        }
    }

    OitTheme(theme, fs) {
        CompositionLocalProvider(LocalTick provides redrawState) {
            val o = LocalOit.current
            val effectiveChromeTheme = if (page == "contract") theme else core.settings.pageTheme(page)
            val cp = if (page == "contract") contractColors().takeIf { it.side != null } else null
            val sideBg = cp?.side ?: o.card
            val chromeO = if (cp == null && effectiveChromeTheme != theme) (THEMES[effectiveChromeTheme] ?: o) else o
            fun navLabel(key: String, base: String): String = when (key) {
                "log" -> if (!core.dm.hourEnabled) "$base  (off)" else base + if (core.dm.awaitingSlot() != null) " ●" else ""
                "settings" -> base + (if (core.settings.pending.isNotEmpty()) "  ⏳${core.settings.pending.size}" else "")
                "comm" -> base + (if (core.comm.unread > 0) " ●" else "")
                else -> base
            }.let { I18n.ic(it) }
            var sidebarOrder by remember(core.dir) { mutableStateOf(SidebarOrder.load(core.dir)) }
            var practicing by remember { mutableStateOf(false) }
            val immersive = page == "course" && practicing
            var sidebarDragging by remember { mutableStateOf(false) }
            ModalNavigationDrawer(drawerState = drawer, gesturesEnabled = !sidebarDragging && !immersive, drawerContent = {
                ModalDrawerSheet(drawerContainerColor = sideBg) {
                    if (cp == null && o.isSerene) {
                        androidx.compose.foundation.layout.Row(
                            Modifier.padding(horizontal = 20.dp, vertical = 18.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            androidx.compose.foundation.Canvas(Modifier.size(24.dp)) {
                                val sw = size.width * 0.068f
                                drawRoundRect(
                                    color = o.accent.copy(alpha = 0.42f),
                                    topLeft = androidx.compose.ui.geometry.Offset(size.width * 0.1f, size.height * 0.1f),
                                    size = androidx.compose.ui.geometry.Size(size.width * 0.8f, size.height * 0.8f),
                                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(size.width * 0.25f),
                                    style = androidx.compose.ui.graphics.drawscope.Stroke(sw),
                                )
                                drawCircle(
                                    color = o.accent,
                                    radius = size.width * 0.21f,
                                    style = androidx.compose.ui.graphics.drawscope.Stroke(sw * 1.1f),
                                )
                            }
                            Text(
                                "OIT",
                                fontWeight = FontWeight.Bold,
                                fontSize = 18.sp,
                                letterSpacing = 4.sp,
                                color = o.strong,
                                modifier = Modifier.padding(start = 10.dp),
                            )
                        }
                        Spacer(Modifier.height(4.dp))
                    } else {
                        Text("OIT", fontWeight = FontWeight.Bold, fontSize = 20.sp, color = cp?.text ?: o.text,
                            modifier = Modifier.padding(20.dp))
                        HorizontalDivider(color = cp?.line ?: o.border)
                        Spacer(Modifier.height(8.dp))
                    }
                    SidebarNavList(
                        pages = pages,
                        order = sidebarOrder,
                        currentPage = page,
                        cp = cp,
                        sideBg = sideBg,
                        navLabel = ::navLabel,
                        onSelect = { key -> go(key); scope.launch { drawer.close() } },
                        onReorder = { next ->
                            sidebarOrder = next
                            scope.launch(kotlinx.coroutines.Dispatchers.IO) { SidebarOrder.save(core.dir, next) }
                        },
                        onDragStateChanged = { sidebarDragging = it },
                        modifier = Modifier.weight(1f).fillMaxWidth(),
                    )
                }
            }) {
                Scaffold(
                    containerColor = cp?.bg ?: chromeO.bg,
                    topBar = {
                        if (!immersive) TopAppBar(
                            title = {
                                val barTitle = when (page) {
                                    "ach" -> tr("🏆  成就")
                                    "cal" -> tr("📅  日历")
                                    "reset" -> tr("🔄  重置")
                                    "settings" -> when (settingsTab) {
                                        "toolbox" -> "工具箱"
                                        "orchestra" -> "Orchestra 手机端"
                                        else -> navLabel(page, tr("⚙  设置"))
                                    }
                                    else -> navLabel(page, tr(pages.firstOrNull { it.first == page }?.second ?: page))
                                }
                                Text(barTitle)
                            },
                            navigationIcon = {
                                TextButton({ scope.launch { drawer.open() } }) { Text(I18n.ic("☰"), fontSize = 22.sp, color = cp?.text ?: chromeO.text) }
                            },
                            colors = TopAppBarDefaults.topAppBarColors(containerColor = cp?.side ?: chromeO.bg,
                                titleContentColor = cp?.text ?: chromeO.text),
                            // 合约页 (横屏) 的顶栏矮一些
                            expandedHeight = if (page == "contract") 44.dp else TopAppBarDefaults.TopAppBarExpandedHeight,
                        )
                    },
                    snackbarHost = {
                        SnackbarHost(snack) { d ->
                            val c = when (snackKind) { "success" -> o.success; "warn" -> o.warn; "error" -> o.danger; else -> o.accent }
                            Snackbar(d, containerColor = o.card, contentColor = o.text, actionColor = c,
                                shape = RoundedCornerShape(8.dp), modifier = Modifier.padding(8.dp))
                        }
                    },
                ) { pad ->
                  Box(Modifier.padding(pad).fillMaxSize()) {
                    Column(Modifier.fillMaxSize()) {
                        if (app.vpnNeedsPermission && !core.settings.devMode) {
                            Row(Modifier.fillMaxWidth().background(o.dangerBg).padding(horizontal = 16.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Text(tr("断网功能已停止"), color = o.danger, modifier = Modifier.weight(1f))
                                DangerButton(tr("授予 VPN 权限")) { act.requestVpn() }
                            }
                        } else if (com.obliphur.oit.service.OitVpnService.leak && !core.settings.devMode) {
                            Row(Modifier.fillMaxWidth().background(o.dangerBg).padding(horizontal = 16.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Text(tr("断网未生效"), color = o.danger, modifier = Modifier.weight(1f))
                                DangerButton(tr("重新建立 VPN")) { com.obliphur.oit.service.OitVpnService.rebuild(act) }
                            }
                        }
                        // 绑定了其他设备, 系统却会在后台 / 熄屏时限制 OIT: 同步会停 (MECHANICS 15.3)
                        // 也包括: 查到 OIT 最近确实被系统冻结过 (手机厂商自己的后台限制, 例如 vivo 没有"允许后台高耗电")
                        val bgPaused = com.obliphur.oit.service.Background.pausedRecently()
                        if (core.hasPeers() && (!com.obliphur.oit.service.Background.ok(act) || bgPaused)) {
                            Row(Modifier.fillMaxWidth().background(o.dangerBg).padding(horizontal = 16.dp, vertical = 8.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Text(if (bgPaused) tr("OIT 在后台被系统暂停过, 这段时间没有同步") else tr("在后台 / 熄屏时同步会被系统暂停"),
                                    color = o.danger, modifier = Modifier.weight(1f))
                                DangerButton(tr("去解除")) {
                                    val bg = com.obliphur.oit.service.Background
                                    when {
                                        !bg.batteryIgnored(act) -> bg.requestBattery(act)
                                        bgPaused && bg.hasOemPage(act) -> bg.openOem(act)
                                        else -> go("settings:basic")
                                    }
                                }
                            }
                        }
                        androidx.compose.runtime.key(page) {
                        val scroll = rememberScrollState()
                        val scrollable = !inToolbox && page != "course" && page != "log" && page != "stats" && page != "contract" && page != "comm"
                        val showDock = shareUi.first && shareUi.second.isNotEmpty()
                        val shareAi = showDock && shareUi.second in Comm.SHARE_DATA_PAGES && core.comm.shareHasAi()
                        Box(Modifier.weight(1f).fillMaxWidth()) {
                        val pageTheme = core.settings.pageTheme(page)
                        val wrapPageTheme: @Composable (@Composable () -> Unit) -> Unit = { body ->
                            if (page != "contract" && pageTheme != theme) OitTheme(pageTheme, fs, body) else body()
                        }
                        wrapPageTheme {
                        Column(if (scrollable) Modifier.verticalScroll(scroll) else Modifier.fillMaxSize()) {
                            when (page) {
                                "timer" -> TimerScreen()
                                "net" -> NetScreen()
                                "comm" -> CommScreen { go(it) }
                                "log" -> HourLogScreen { go(it) }
                                "cal" -> {
                                    androidx.activity.compose.BackHandler { go("stats:overview") }
                                    CalendarScreen()
                                }
                                "stats" -> StatsScreen(statsTab) { statsTab = it }
                                "course" -> CourseScreen(scroll, onPractice = { practicing = it }) { go(it) }
                                "contract" -> {
                                    // 合约页主题是都市之意: 合约页换成像素字体 (没下载好之前用系统字体)
                                    val px = if (core.settings.str("CONTRACT_THEME") == "urban") PixelFont.family.value else null
                                    if (px != null) androidx.compose.material3.ProvideTextStyle(
                                        androidx.compose.ui.text.TextStyle(fontFamily = px)) { ContractScreen() }
                                    else ContractScreen()
                                }
                                "ach" -> {
                                    androidx.activity.compose.BackHandler { go("stats:ach") }
                                    AchievementScreen { go("stats:ach") }
                                }
                                "settings" -> SettingsScreen(settingsTab, { settingsTab = it }, act, drawer.isClosed)
                                "reset" -> {
                                    androidx.activity.compose.BackHandler { go("settings:basic") }
                                    ResetScreen { go("settings:basic") }
                                }
                            }
                        }
                        if (shareAi && shareUi.third == "ai") ShareAiScreen(shareUi.second)       // 看 AI 的数据: 盖在原页面上
                        }
                        }
                        if (showDock) ShareDock(shareUi.second, shareAi)
                        }
                    }
                    // "我累了" 固定在 Timer 页的右下角
                    if (page == "timer") BonusCorner(Modifier.align(Alignment.BottomEnd))
                  }
                }
            }
            // 指令页整页盖在界面上 (遮住顶栏), 左上角 × 或返回键退出
            if (page == "prescript") {
                val pTheme = core.settings.pageTheme("prescript")
                OitTheme(pTheme, fs) {
                    PrescriptScreen { go(prescriptBack.takeIf { it != "prescript" } ?: "timer") }
                }
            }
            // 换走了都市之意主题: 指令页不存在了
            if (page == "prescript" && theme != "urban_will") LaunchedEffect(Unit) { page = "timer" }
            // 达成成就的提示浮在界面上, 手动关闭才消失 (MECHANICS 17)
            AchievementPopups { go("stats:ach") }
            // 黑雾开始时正看着设置 / 成就: 离开
            if (page in setOf("settings", "ach") && core.contract.fog()) LaunchedEffect(Unit) { page = "timer" }
            if (needName) NameDialog { core.setUsername(it); needName = false }
            else notices.firstOrNull()?.let { n ->
                AlertDialog(
                    onDismissRequest = { core.closeNotice(n.id, null) },
                    title = { Text(n.title) },
                    text = { Text(n.message) },
                    confirmButton = {
                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            for (b in n.buttons.sortedBy { it.primary }) {
                                TextButton({
                                    core.closeNotice(n.id, b.action)
                                    n.page?.let { p -> if (b.action != "ok") go(p) }
                                }) { Text(b.label, color = if (b.primary) o.accent else o.dim) }
                            }
                        }
                    },
                    containerColor = o.bg,
                )
            }
            // 睡眠 (MECHANICS 23): 盖住整个界面, 空白背景, 正中一个"起床"; 程序 (VPN 防修改, 同步, 自启动) 照常运行
            if (core.timer.sleepState.collectAsState().value != null) {
                androidx.activity.compose.BackHandler { }
                androidx.compose.foundation.layout.Box(
                    Modifier.fillMaxSize().background(o.bg).clickable(enabled = true, onClick = {}),
                    contentAlignment = Alignment.Center,
                ) {
                    if (theme == "urban_will") {
                        // 都市之意: 正中是指令页的那个图标, "醒来" 在它下面一点
                        androidx.compose.foundation.Image(androidx.compose.ui.res.painterResource(com.obliphur.oit.R.drawable.prescript_index),
                            contentDescription = null, modifier = Modifier.size(128.dp))
                        Box(Modifier.align(Alignment.Center).offset(y = 120.dp)) {
                            // 和电脑版一样: 只有蓝色的字, 没有按钮底色
                            TextButton({ core.timer.wake() }) { Text(tr("醒来"), color = o.accent, fontSize = 18.sp) }
                        }
                    } else AccentButton(tr("☀  起床")) { core.timer.wake() }
                }
            }
            if (reloading) {
                androidx.compose.foundation.layout.Box(
                    Modifier.fillMaxSize().background(o.bg)
                        .clickable(enabled = true, onClick = {}),        // 加载中不响应点击
                    contentAlignment = Alignment.Center,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(tr("正在重新加载界面…"), color = o.text, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                        Text(tr("请稍候"), color = o.dim, fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp))
                        androidx.compose.material3.LinearProgressIndicator(color = o.accent, trackColor = o.border,
                            modifier = Modifier.padding(top = 18.dp).fillMaxWidth(0.6f))
                    }
                }
            }
        }
    }
}

/** 填写用户名 (MECHANICS 1.1): 不填就关不掉. */
@Composable
private fun NameDialog(onDone: (String) -> Unit) {
    val o = com.obliphur.oit.ui.LocalOit.current
    var name by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = {},
        title = { Text(tr("👤  你的名字")) },
        text = {
            androidx.compose.foundation.layout.Column {
                Text(tr("初次见面.怎么称呼你?"))
                OutlinedTextField(name, { name = it.take(com.obliphur.oit.core.Cfg.USERNAME_MAX) }, singleLine = true,
                    modifier = Modifier.padding(top = 12.dp))
            }
        },
        confirmButton = {
            TextButton({ onDone(name.trim()) }, enabled = name.isNotBlank()) {
                Text(tr("确定"), color = if (name.isNotBlank()) o.accent else o.dim)
            }
        },
        containerColor = o.bg,
        properties = androidx.compose.ui.window.DialogProperties(dismissOnBackPress = false, dismissOnClickOutside = false),
    )
}
