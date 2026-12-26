"""Keep the local Cable Mode tuner responsive; callbacks and bounded startup timeout."""
import xbmc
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
    while not monitor.abortRequested():
        if monitor.waitForAbort(0.25):
            break
        try:
            poll_playback(player)
        except Exception as exc:
            xbmc.log("AIRx tuner timeout check failed: " + str(exc), xbmc.LOGERROR)

if __name__ == "__main__":
    run()
