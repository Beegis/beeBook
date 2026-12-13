# -*- coding: utf-8 -*-
def classFactory(iface):
    from .beebook_plugin import BeeBookPlugin
    return BeeBookPlugin(iface)
