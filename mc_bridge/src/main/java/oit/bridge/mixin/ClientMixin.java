package oit.bridge.mixin;

import net.minecraft.client.MinecraftClient;
import oit.bridge.Managed;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(MinecraftClient.class)
abstract class ClientMixin {
    @Inject(method = "render(Z)V", at = @At("HEAD"))
    private void oit$frame(boolean tick, CallbackInfo ci) {
        Managed.frame((MinecraftClient) (Object) this);
    }

    @Inject(method = "onWindowFocusChanged", at = @At("TAIL"))
    private void oit$focus(boolean focused, CallbackInfo ci) {
        if (!focused) Managed.release((MinecraftClient) (Object) this);
    }
}
