"""Keep the local Cable Mode tuner responsive; callbacks and bounded startup timeout."""
import time
import xbmc
import xbmcaddon
import xbmcvfs
from addon_settings import apply_default_once, OVERLAY_SETTINGS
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
    profile = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.video.airxelite').getAddonInfo('profile'))
    overlay_done = set()
    next_overlay_check = 0.0
    while not monitor.abortRequested():
        if monitor.waitForAbort(0.25):
            break
        if len(overlay_done) < len(OVERLAY_SETTINGS) and time.monotonic() >= next_overlay_check:
            next_overlay_check = time.monotonic() + 10.0
            for addon_id in OVERLAY_SETTINGS:
                if addon_id not in overlay_done and apply_default_once(xbmcaddon.Addon, profile, addon_id):
                    overlay_done.add(addon_id)
        try:
            poll_playback(player)
        except Exception as exc:
            xbmc.log("AIRx tuner timeout check failed: " + str(exc), xbmc.LOGERROR)

if __name__ == "__main__":
    run()
