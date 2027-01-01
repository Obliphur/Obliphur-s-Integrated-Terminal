package oit.bridge.mixin;

import net.minecraft.client.Mouse;
import oit.bridge.Managed;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Mouse.class)
abstract class MouseMixin {
    // 初次自动进入世界时不抢占宿主光标，等可见且有焦点后再由点击锁定。
    @Inject(method = "lockCursor", at = @At("HEAD"), cancellable = true)
    private void oit$lock(CallbackInfo ci) {
        if (!Managed.focused()) ci.cancel();
    }

    @Inject(method = "onMouseButton", at = @At("HEAD"), cancellable = true)
    private void oit$button(long window, int button, int action, int mods, CallbackInfo ci) {
        if (action != 0 && !Managed.focused()) ci.cancel();
    }

    @Inject(method = "onMouseScroll", at = @At("HEAD"), cancellable = true)
    private void oit$scroll(long window, double x, double y, CallbackInfo ci) {
        if (!Managed.focused()) ci.cancel();
    }
}
