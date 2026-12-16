CREATE TABLE IF NOT EXISTS site_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    revision INTEGER NOT NULL CHECK (revision > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 48),
    intro TEXT NOT NULL CHECK (length(trim(intro)) BETWEEN 1 AND 120),
    button TEXT NOT NULL CHECK (length(trim(button)) BETWEEN 1 AND 26),
    kind TEXT NOT NULL CHECK (kind IN ('image', 'video')),
    image_url TEXT,
    video_url TEXT NOT NULL,
    poster_url TEXT NOT NULL,
    CHECK (kind <> 'image' OR image_url IS NOT NULL)
);
