"""Keep Cable Mode responsive and apply Elementum quiet UI defaults once installed."""
import time
import xbmc
import xbmcaddon
import xbmcvfs
from addon_settings import apply_default_once
from cable_remote import handle_playback_error, mark_playback_started, poll_playback, playback_stopped

class AIRxPlaybackMonitor(xbmc.Player):
    def onAVStarted(self):
        mark_playback_started(self)

    def onPlayBackError(self):
        try:
            handle_playback_error(self)
        except Exception as exc:
            xbmc.log("AIRx playback recovery failed: " + str(exc), xbmc.LOGERROR)

    def onPlayBackStopped(self):
        playback_stopped()

    def onPlayBackEnded(self):
        try:
            handle_playback_error(self)
        except Exception as exc:
            xbmc.log("AIRx end-of-stream recovery failed: " + str(exc), xbmc.LOGERROR)

def run():
    monitor = xbmc.Monitor()
    player = AIRxPlaybackMonitor()
    profile = xbmcvfs.translatePath(
        xbmcaddon.Addon("plugin.video.airxelite").getAddonInfo("profile"))
    quiet_defaults_applied = False
    next_settings_check = 0.0
    while not monitor.abortRequested():
        if monitor.waitForAbort(0.25):
            break
        if not quiet_defaults_applied and time.monotonic() >= next_settings_check:
            next_settings_check = time.monotonic() + 10.0
            quiet_defaults_applied = apply_default_once(xbmcaddon.Addon, profile)
        try:
            poll_playback(player)
        except Exception as exc:
            xbmc.log("AIRx tuner timeout check failed: " + str(exc), xbmc.LOGERROR)

if __name__ == "__main__":
    run()
