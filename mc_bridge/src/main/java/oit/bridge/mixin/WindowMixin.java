package oit.bridge.mixin;

import net.minecraft.client.util.Window;
import oit.bridge.Managed;
import org.lwjgl.glfw.GLFW;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Window.class)
abstract class WindowMixin {
    @Shadow private boolean fullscreen;
    @Shadow public abstract long getHandle();

    // 在 GLFW 创建原生 HWND 前设置；创建完成后再隐藏会闪现首帧。
    @Redirect(method = "<init>", at = @At(value = "INVOKE", remap = false,
            target = "Lorg/lwjgl/glfw/GLFW;glfwCreateWindow(IILjava/lang/CharSequence;JJ)J"))
    private long oit$create(int width, int height, CharSequence title, long monitor, long share) {
        fullscreen = false;
        GLFW.glfwWindowHint(GLFW.GLFW_VISIBLE, GLFW.GLFW_FALSE);
        GLFW.glfwWindowHint(GLFW.GLFW_FOCUSED, GLFW.GLFW_FALSE);
        GLFW.glfwWindowHint(GLFW.GLFW_FOCUS_ON_SHOW, GLFW.GLFW_FALSE);
        return GLFW.glfwCreateWindow(width, height, title, 0L, share);
    }

    @Redirect(method = "<init>", require = 0, at = @At(value = "INVOKE", remap = false,
            target = "Lorg/lwjgl/glfw/GLFW;glfwShowWindow(J)V"))
    private void oit$leaveHidden(long handle) { }

    @Inject(method = "<init>", at = @At("RETURN"))
    private void oit$publish(CallbackInfo ci) { Managed.opened(getHandle()); }

    @Inject(method = "toggleFullscreen", at = @At("HEAD"), cancellable = true)
    private void oit$windowedOnly(CallbackInfo ci) { ci.cancel(); }
}
