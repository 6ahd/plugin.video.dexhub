# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Frodo19
"""Small helpers shared by the service and the logo overlay."""
import re

import xbmc
import xbmcaddon
import xbmcvfs

ID = 'service.codec.logos'
ROOT = xbmcvfs.translatePath(xbmcaddon.Addon(ID).getAddonInfo('path'))


def log(msg, level=xbmc.LOGINFO):
    xbmc.log('[%s] %s' % (ID, msg), level)


def _hex(value):
    v = (value or '').strip().lstrip('#').upper()
    return v if re.fullmatch(r'[0-9A-F]{6}|[0-9A-F]{8}', v) else ''
