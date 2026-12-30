# -*- coding: utf-8 -*-
#
# Copyright (C) 2026 Jörg Keller
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#

register(
    VIEW,
    id="descendantview",
    name=_("Descendants"),
    category=("Ancestry", _("Charts")),
    description=_("The view showing descendants of the selected person"),
    version="1.0.0",
    gramps_target_version="6.0",
    status=STABLE,
    fname="DescendantView.py",
    authors=["Jörg Keller"],
    authors_email=[""],
    viewclass="DescendantView",
    icons=[("gramps-descendant-view", _("Descendants"))],
    stock_icon="gramps-descendant-view",
    help_url="Addon:DescendantView",
)
