package oit.bridge.mixin;

import net.minecraft.server.MinecraftServer;
import oit.bridge.Managed;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(MinecraftServer.class)
abstract class ServerMixin {
    @Inject(method = "loadWorld()V", at = @At("RETURN"))
    private void oit$platform(CallbackInfo ci) {
        Managed.prepareWorld((MinecraftServer) (Object) this);
    }

    // 严禁用先前自动保存或初始化平台的返回值代替关服刷盘。
    @Inject(method = "shutdown()V", at = @At("HEAD"))
    private void oit$beginShutdown(CallbackInfo ci) {
        Managed.saved((MinecraftServer) (Object) this, false);
    }

    @Inject(method = "save(ZZZ)Z", at = @At("RETURN"))
    private void oit$flush(boolean quiet, boolean flush, boolean force, CallbackInfoReturnable<Boolean> ci) {
        if (flush) Managed.saved((MinecraftServer) (Object) this, ci.getReturnValueZ());
    }

    @Inject(method = "shutdown()V", at = @At("RETURN"))
    private void oit$closed(CallbackInfo ci) {
        Managed.shutdown((MinecraftServer) (Object) this);
    }
}
