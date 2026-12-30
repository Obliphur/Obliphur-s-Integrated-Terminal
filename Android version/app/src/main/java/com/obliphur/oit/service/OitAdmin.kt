package com.obliphur.oit.service

import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import com.obliphur.oit.OitApp
import com.obliphur.oit.core.tr

/**
 * 卸载保护 (MECHANICS 9.2): Android 不会在应用被卸载时通知应用自己, 但已经激活的设备管理员必须先取消激活才能卸载.
 * 绑定了其他设备的 OIT 请用户激活 (设置 → 设备同步); 取消激活 = 马上要卸载了 (系统弹出的确认框里写着后果),
 * 这时 OIT 还在, 来得及请每台绑定的设备清空数据并解除绑定 (和 Reset 页的"卸载 OIT"一样), 本机的数据也一起清空.
 */
class OitAdmin : DeviceAdminReceiver() {
    override fun onEnabled(context: Context, intent: Intent) {
        note(context, "onEnabled")
    }

    override fun onDisableRequested(context: Context, intent: Intent): CharSequence {
        note(context, "onDisableRequested")
        return tr("取消激活后就可以卸载 OIT. 现在取消: 本机和所有绑定设备上的 OIT 数据都会被清空, 绑定也会解除.")
    }

    override fun onDisabled(context: Context, intent: Intent) {
        note(context, "onDisabled: peers=" + runCatching { OitApp.instance.sync?.peers()?.size }.getOrNull())
        val app = runCatching { OitApp.instance }.getOrNull() ?: return
        if (app.sync?.peers().isNullOrEmpty()) return
        val pending = goAsync()
        val finished = java.util.concurrent.atomic.AtomicBoolean(false)
        fun done() {
            if (finished.compareAndSet(false, true)) {
                note(context, "onDisabled done")
                runCatching { pending.finish() }
            }
        }
        // 最长 5 秒兜底释放 BroadcastReceiver，避免 ANR
        android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({ done() }, 5000L)
        runCatching {
            app.resetAll(uninstall = true) { done() }
        }.onFailure {
            note(context, "onDisabled failed: $it")
            done()
        }
    }

    companion object {
        /** 卸载保护的流水 (filesDir/admin.log): 取消激活时有没有收到通知, 做到哪一步 —— 排查"保护没生效"用 (手机的 logcat 看不到). */
        fun note(ctx: Context, text: String) {
            runCatching {
                java.io.File(ctx.filesDir, "admin.log").appendText("${java.time.LocalDateTime.now()} [${android.os.Process.myPid()}] $text\n")
            }
        }

        fun component(ctx: Context) = ComponentName(ctx, OitAdmin::class.java)

        fun active(ctx: Context): Boolean =
            ctx.getSystemService(DevicePolicyManager::class.java).isAdminActive(component(ctx))

        /** 系统的"激活设备管理员"界面的 Intent. 注意**不能**带 FLAG_ACTIVITY_NEW_TASK: 系统的 DeviceAdminAdd 看到它会直接 finish
         *  ("Cannot start ADD_DEVICE_ADMIN as a new task"), 界面一闪就没了, 卸载保护就永远激活不了. 要从 Activity 里用 startActivityForResult 打开. */
        fun requestIntent(ctx: Context): Intent = Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN)
            .putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, component(ctx))
            .putExtra(DevicePolicyManager.EXTRA_ADD_EXPLANATION,
                tr("激活后, 卸载 OIT 前必须先取消激活, 取消时 OIT 会请其他设备清空数据."))

        /** 打开系统的激活界面 (从界面的 Activity 里). 返回是不是打开了. */
        fun request(ctx: Context): Boolean {
            var c: Context? = ctx
            while (c is android.content.ContextWrapper && c !is android.app.Activity) c = c.baseContext
            val act = c as? android.app.Activity ?: return false
            return runCatching { act.startActivityForResult(requestIntent(ctx), 4701); true }.getOrDefault(false)
        }
    }
}
