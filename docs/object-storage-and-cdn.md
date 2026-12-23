# Object storage, and pictures through a CDN

Both are optional and off. They are independent of each other: an object storage is
where the server keeps its files, a CDN is what visitors load them from.

**Experimental.** Both were tried only against a stand-in for the storage and the CDN, never against a real
provider. Keep your local files, or a backup of them, until you have seen it work with yours.

## Object storage

Pictures and thumbnails go to a bucket in place of `posts/` and `thumbs/` in the data
folder. It is made for any storage that speaks S3. The database, uploads that are not posts yet
and the cache stay on the server's own disk.

```bash
NEKO_S3_ENDPOINT=https://s3.example.com   # without the bucket
NEKO_S3_BUCKET=pictures
NEKO_S3_REGION=us-east-1                  # as the storage says; Cloudflare R2: auto
NEKO_S3_KEY_ID=...
NEKO_S3_SECRET=...
NEKO_S3_PREFIX=neko                       # optional: a folder in the bucket
```

- Keep the bucket private. The server reads it and checks who may see what.
- The key needs to read, write, delete and list in this bucket. Without the right to
  list, a missing file answers 403 and the server takes the storage to be broken.
- FFmpeg, the taggers and the optimizer work on a copy that is on the server's disk
  for as long as they need it, so leave room for the largest video a few times over.
- Thumbnails that were looked at lately stay in the cache folder, up to 512 MB of them.
  `NEKO_THUMB_CACHE_MB` changes that; 0 keeps none.
- Before it sends a file, the server writes down that it did. If it is killed before the post is
  saved, it removes that file a day later, and what the storage refused to remove it tries again
  every hour. It removes nothing else: files that no post has, such as after you restored an older
  copy of the database, stay in the bucket until you remove them.
- Have the storage end unfinished multipart uploads after a day. A server that is
  killed during a large upload leaves the parts behind.

**Moving a library there.** With the variables set, from the `backend` folder:

```bash
python -m app.media.copy_to_object_storage
```

It sends what is not there in its full size, so it can be stopped and run again, and it
deletes nothing. Run it while the server is up, stop the server, run it again for what
was added meanwhile, and start the server with the variables set. Keep the two folders
until you have seen that it works.

## Pictures through a CDN

An admin sets it in the settings. Posts then carry links to the CDN, signed and good for
a limited time, and the CDN asks this server for each file once. It is made for any CDN
that fetches from a server of yours.

- It has to pass on the whole path as it is, keep to `Cache-Control`, pass on the headers
  and leave the files alone (no image optimisation). The test button checks this.
- With `NEKO_ORIGIN_SECRET` set, the CDN sends it in `X-Origin-Secret`, like the one in
  front of the site does.
- Give the CDN a host name of its own, without the site's cookies.

**What a link means.** Whoever has one can open the picture until it runs out, signed in
or not. Links live for half of the chosen hours at the least and for all of them at the
most. Ending a share, or switching an account off, takes effect in the pictures already
linked to when the links run out. "New key" ends all of them at once.

**Deleted pictures.** This server stops answering for them at once, but the CDN may still
have a copy until the link runs out. With Cloudflare the server has the copies cleared:
enter the zone ID and an API token that may only purge the cache of that zone. What
cannot be cleared is tried again, also after a restart, and an admin sees it among the
background failures. With another CDN, choose a short life for the links.
