package oit.bridge.mixin;

import net.minecraft.client.Keyboard;
import oit.bridge.Managed;
import org.lwjgl.glfw.GLFW;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Keyboard.class)
abstract class KeyboardMixin {
    @Inject(method = "onKey", at = @At("HEAD"), cancellable = true)
    private void oit$key(long window, int key, int scan, int action, int mods, CallbackInfo ci) {
        if (key == GLFW.GLFW_KEY_F11 || (action != GLFW.GLFW_RELEASE && !Managed.focused())) ci.cancel();
    }
}
