"""AIRx background player monitor: skip favorite channels whose streams fail."""
import xbmc
from cable_remote import handle_playback_error, mark_playback_started


class AIRxPlaybackMonitor(xbmc.Player):
    def onPlayBackStarted(self):
        mark_playback_started()

    def onAVStarted(self):
        mark_playback_started()

    def onPlayBackError(self):
        try:
            handle_playback_error(self)
        except Exception as exc:
            xbmc.log("AIRx playback recovery failed: " + str(exc), xbmc.LOGERROR)


def run():
    monitor = xbmc.Monitor()
    player = AIRxPlaybackMonitor()
    xbmc.log("AIRx favorite-channel recovery service started", xbmc.LOGINFO)
    while not monitor.abortRequested():
        if monitor.waitForAbort(1):
            break
    xbmc.log("AIRx favorite-channel recovery service stopped", xbmc.LOGINFO)


if __name__ == "__main__":
    run()
