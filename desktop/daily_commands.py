"""Everyday things people ask for by name: websites, built-in Windows apps and Settings pages.
One source for the worker (opening them) and the instant phrases. Only these fixed targets
are opened by name, so a spoken word can never become an arbitrary link or program."""
import re

# Websites open in the default browser (Chrome on this PC): a new tab in the open window,
# or a new window when Chrome is closed.
SITES={
    'gmail':'https://mail.google.com','google mail':'https://mail.google.com','my mail':'https://mail.google.com',
    'email':'https://mail.google.com','inbox':'https://mail.google.com',
    'google':'https://www.google.com','youtube':'https://www.youtube.com','google maps':'https://maps.google.com',
    'maps':'https://maps.google.com','google drive':'https://drive.google.com','drive':'https://drive.google.com',
    'google calendar':'https://calendar.google.com','calendar':'https://calendar.google.com',
    'google docs':'https://docs.google.com','docs':'https://docs.google.com','google sheets':'https://sheets.google.com',
    'sheets':'https://sheets.google.com','google slides':'https://slides.google.com','slides':'https://slides.google.com','google meet':'https://meet.google.com',
    'meet':'https://meet.google.com','google photos':'https://photos.google.com','google translate':'https://translate.google.com',
    'translate':'https://translate.google.com','gemini':'https://gemini.google.com','chatgpt website':'https://chatgpt.com',
    'chat gpt':'https://chatgpt.com','claude':'https://claude.ai','github':'https://github.com','linkedin':'https://www.linkedin.com',
    'whatsapp web':'https://web.whatsapp.com','outlook':'https://outlook.live.com','outlook mail':'https://outlook.live.com',
    'twitter':'https://x.com','x':'https://x.com','instagram':'https://www.instagram.com','facebook':'https://www.facebook.com',
    'reddit':'https://www.reddit.com','amazon':'https://www.amazon.in','flipkart':'https://www.flipkart.com',
    'netflix':'https://www.netflix.com','spotify web':'https://open.spotify.com','stack overflow':'https://stackoverflow.com',
    'wikipedia':'https://www.wikipedia.org','news':'https://news.google.com','weather':'https://www.google.com/search?q=weather',
    'openai platform':'https://platform.openai.com','api keys':'https://platform.openai.com/api-keys',
    'linkedin notifications':'https://www.linkedin.com/notifications/','linkedin messages':'https://www.linkedin.com/messaging/',
    'linkedin messaging':'https://www.linkedin.com/messaging/','linkedin jobs':'https://www.linkedin.com/jobs/',
    'linkedin feed':'https://www.linkedin.com/feed/','linkedin profile':'https://www.linkedin.com/in/me/',
    'gmail inbox':'https://mail.google.com/mail/u/0/#inbox','unread emails':'https://mail.google.com/mail/u/0/#search/is%3Aunread',
    'unread mail':'https://mail.google.com/mail/u/0/#search/is%3Aunread','sent mail':'https://mail.google.com/mail/u/0/#sent',
    'youtube subscriptions':'https://www.youtube.com/feed/subscriptions','youtube history':'https://www.youtube.com/feed/history',
    'watch later':'https://www.youtube.com/playlist?list=WL',
}

# How a site names its tabs, where the bare domain is not it: Google's apps say "Google Docs", X ends "/ X".
# Every other site: its domain without www and the ending ("amazon" for www.amazon.in).
TITLE_MARKS={
    'https://www.google.com':('google','google search'),'https://mail.google.com':('gmail',),
    'https://maps.google.com':('google maps',),'https://drive.google.com':('google drive',),
    'https://calendar.google.com':('google calendar',),'https://docs.google.com':('google docs',),
    'https://sheets.google.com':('google sheets',),'https://slides.google.com':('google slides',),
    'https://meet.google.com':('google meet','meet'),'https://photos.google.com':('google photos',),
    'https://translate.google.com':('google translate',),'https://gemini.google.com':('gemini','google gemini'),
    'https://news.google.com':('google news',),'https://web.whatsapp.com':('whatsapp',),
    'https://outlook.live.com':('outlook',),'https://open.spotify.com':('spotify',),
    'https://stackoverflow.com':('stack overflow',),'https://platform.openai.com':('openai platform','openai'),
}
# Home pages whose title never names the site.
HOME_TITLES={'https://www.flipkart.com':('online shopping site for mobiles, electronics',)}


def site_marks(url):
    """What a tab title of this site says, lowercase: ('youtube',) for https://www.youtube.com."""
    from urllib.parse import urlsplit
    base=url.rstrip('/')
    if base in TITLE_MARKS:return TITLE_MARKS[base]
    labels=(urlsplit(url).hostname or '').removeprefix('www.').split('.')
    return (labels[0],) if len(labels)==2 else ()


def is_home(url):
    """A site's front page (https://www.youtube.com), not a page inside it (LinkedIn notifications, a search)."""
    from urllib.parse import urlsplit
    parts=urlsplit(url)
    return parts.path in ('','/') and not parts.query and not parts.fragment


# Built-in Windows apps that have no Start-menu shortcut file (Store apps), opened by their URI.
WINDOWS_APPS={
    'camera':'microsoft.windows.camera:','clock':'ms-clock:','alarm':'ms-clock:','alarms':'ms-clock:','timer':'ms-clock:',
    'stopwatch':'ms-clock:','calculator':'calculator:','photos':'ms-photos:','microsoft store':'ms-windows-store:',
    'store':'ms-windows-store:','snipping tool':'ms-screenclip:','screen snip':'ms-screenclip:','settings':'ms-settings:',
    'weather app':'bingweather:','maps app':'bingmaps:','windows security':'windowsdefender:','calendar app':'outlookcal:',
    'mail app':'outlookmail:','people':'ms-people:',
}

# "open bluetooth settings", "open sound settings" ...
SETTINGS_PAGES={
    'bluetooth':'bluetooth','wifi':'network-wifi','wi fi':'network-wifi','network':'network','internet':'network',
    'sound':'sound','audio':'sound','volume':'sound','display':'display','screen':'display','brightness':'display',
    'night light':'nightlight','battery':'batterysaver','power':'powersleep','sleep':'powersleep',
    'apps':'appsfeatures','installed apps':'appsfeatures','default apps':'defaultapps','notifications':'notifications',
    'personalization':'personalization','background':'personalization-background','wallpaper':'personalization-background',
    'themes':'themes','dark mode':'colors','colors':'colors','mouse':'mousetouchpad','touchpad':'devices-touchpad',
    'keyboard':'keyboard','language':'regionlanguage','time':'dateandtime','date and time':'dateandtime',
    'updates':'windowsupdate','windows update':'windowsupdate','privacy':'privacy','microphone':'privacy-microphone',
    'camera privacy':'privacy-webcam','storage':'storagesense','printers':'printers','devices':'devices',
    'accounts':'yourinfo','about':'about','system':'system','focus':'quiethours','do not disturb':'quiethours',
}

_FILLER=re.compile(r"^(?:the|my|a|an|our)\s+|\s+(?:app|application|website|site|page|in chrome|on chrome|in the browser)$",re.I)


def clean(name):
    value=name.strip().strip('"').lower().rstrip('.!?')
    for _ in range(3):value=_FILLER.sub('',value).strip()
    return re.sub(r'\s+',' ',value)


def resolve(name):
    """('url'|'uri', target) for a known everyday name, else None."""
    value=clean(name)
    settings=re.fullmatch(r'(.+?) settings?',value)
    if settings and settings[1] in SETTINGS_PAGES:return 'uri','ms-settings:'+SETTINGS_PAGES[settings[1]]
    if value in SITES:return 'url',SITES[value]
    if value in WINDOWS_APPS:return 'uri',WINDOWS_APPS[value]
    domain=re.fullmatch(r'([a-z0-9-]+\.)+(?:com|org|net|in|io|ai|dev|edu|gov|co\.in|co)',value)
    if domain:return 'url','https://'+value  # "open gmail.com"
    return None
