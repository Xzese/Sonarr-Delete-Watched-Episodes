-- Plex has scanned two local files. Supply the external IDs normally provided online.
.bail on
BEGIN;
INSERT INTO tags(tag, tag_type) VALUES ('tvdb://99', 314), ('tvdb://101', 314), ('tvdb://102', 314);
INSERT INTO taggings(metadata_item_id, tag_id, [index])
SELECT m.id, t.id, 0 FROM metadata_items m JOIN tags t
ON t.tag = 'tvdb://' || CASE m.metadata_type WHEN 2 THEN 99 WHEN 4 THEN 100 + m.[index] END
WHERE t.tag_type = 314;
COMMIT;
