"""AIRx offline Kodi API acceptance probe. Original test code, MIT licensed."""
import os
import sys
from urllib.parse import parse_qs
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

handle = int(sys.argv[1])
base = sys.argv[0]
args = parse_qs(sys.argv[2].lstrip('?'))
addon = xbmcaddon.Addon()
path = os.path.join(xbmcvfs.translatePath(addon.getAddonInfo('path')), 'test.mp4')
if args.get('play') == ['1']:
    assert xbmcvfs.exists(path), 'Test clip missing'
    item = xbmcgui.ListItem(path=path, offscreen=True)
    xbmcplugin.setResolvedUrl(handle, True, item)
    xbmc.log('AIRX_B05_PROBE_RESOLVED_OK', xbmc.LOGINFO)
else:
    xbmcplugin.setContent(handle, 'movies')
    item = xbmcgui.ListItem(label='Play AIRx offline test pattern')
    tag = item.getVideoInfoTag()
    tag.setTitle('AIRx offline test pattern')
    tag.setMediaType('movie')
    item.setProperty('IsPlayable', 'true')
    xbmcplugin.addDirectoryItem(handle, base+'?play=1', item, False)
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    xbmc.log('AIRX_B05_PROBE_LISTING_OK', xbmc.LOGINFO)
