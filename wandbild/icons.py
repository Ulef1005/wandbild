"""Our own line icons, 24 x 24, drawn for this app. The admin app and the wall use the same ones."""
PATHS = {
    "sun": '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7"/>',
    "clouds": '<path d="M7 18.5h10a4 4 0 0 0 .6-7.95A5.6 5.6 0 0 0 6.9 9.9 4.35 4.35 0 0 0 7 18.5Z"/>',
    "rain": '<path d="M7 14.5h10a3.7 3.7 0 0 0 .5-7.35A5.3 5.3 0 0 0 7.3 6.6 3.98 3.98 0 0 0 7 14.5ZM8 17.6l-1 3M12.5 17.6l-1 3M17 17.6l-1 3"/>',
    "snow": '<path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9M9.6 4.6 12 7l2.4-2.4M9.6 19.4 12 17l2.4 2.4"/>',
    "storm": '<path d="M7 14.5h1.6M15.6 14.5H17a3.7 3.7 0 0 0 .5-7.35A5.3 5.3 0 0 0 7.3 6.6 3.98 3.98 0 0 0 7 14.5M12.8 11l-3 5h4l-2.6 5"/>',
    "fog": '<path d="M7 12.5h10a3.4 3.4 0 0 0 .4-6.75A5 5 0 0 0 7.6 5.4 3.6 3.6 0 0 0 7 12.5ZM4 16.4h16M7 20h10"/>',
    "calendar": '<rect x="3.8" y="5" width="16.4" height="15.4" rx="1.6"/><path d="M3.8 9.8h16.4M8.4 2.9v4M15.6 2.9v4"/>',
    "gift": '<path d="M4.6 11.4v9h14.8v-9M3.4 7.4h17.2v4H3.4zM12 7.4v13M12 7.2C10.8 3.2 6.4 2.6 6.6 5.2 6.7 6.8 9 7.2 12 7.2c3 0 5.3-.4 5.4-2 .2-2.6-4.2-2-5.4 2Z"/>',
    "hourglass": '<path d="M6 3h12M6 21h12M7.4 3c0 5 4.6 6 4.6 9s-4.6 4-4.6 9M16.6 3c0 5-4.6 6-4.6 9s4.6 4 4.6 9"/>',
    "bin": '<path d="M4 6.6h16M9 6.4V3.6h6v2.8M6 6.8l1 13.6h10l1-13.6M10.2 10.4v6.4M13.8 10.4v6.4"/>',
    "moon": '<path d="M19.6 14.4A8.2 8.2 0 0 1 9.6 4.4a8.2 8.2 0 1 0 10 10Z"/>',
    "note": '<path d="M5 3.6h14v11.2l-5.4 5.6H5zM13.4 20.2v-5.6h5.4M8.4 8h7.2M8.4 11.6h4.4"/>',
    "house": '<path d="M3.4 11.4 12 3.8l8.6 7.6M5.8 9.6v10.6h12.4V9.6M10 20v-5.6h4V20"/>',
    "link": '<path d="M10.2 13.8a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.1 1.1M13.8 10.2a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.1-1.1"/>',
    "puzzle": '<path d="M4 8h4.4a2.2 2.2 0 1 1 4.2 0H17v4.4a2.2 2.2 0 1 1 0 4.2v3.8H4z"/>',
    "display": '<rect x="2.8" y="4.4" width="18.4" height="12.4" rx="1"/><path d="M8 20.4h8M12 16.8v3.6"/>',
    "browser": '<rect x="2.8" y="4" width="18.4" height="16" rx="1.6"/><path d="M2.8 8.6h18.4M6 6.3h.01M8.6 6.3h.01"/>',
    "frame": '<path d="M3 5h18v14H3zM6.4 8.4h11.2v7.2H6.4zM3 5l3.4 3.4M21 5l-3.4 3.4M3 19l3.4-3.4M21 19l-3.4-3.4"/>',
    "museum": '<path d="M3.2 9.4 12 4l8.8 5.4zM5.6 9.6v8M10 9.6v8M14 9.6v8M18.4 9.6v8M3.2 20.4h17.6M4.4 17.6h15.2"/>',
}


def svg(name: str) -> str:
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{PATHS.get(name, PATHS["puzzle"])}</svg>')
