[Deutsch](README.md) | [English](README.en.md) | [Changelog](CHANGELOG.md) | [TODO](TODO.en.md) | [Guides](docs/README.md)

<p align="center">
  <img src="assets/icon-256.png" alt="WOLKENErnte" width="140">
</p>

# WOLKENErnte

Harvest photos and videos from your clouds – and clear them out over there.

Photos end up scattered: some at Google, some at Apple, some at Proton, plus
OneDrive, Dropbox and your own Nextcloud. WOLKENErnte brings them to a place of
your choosing, orders them by capture date, finds duplicates – and clears out at
the source, on your word, whatever you no longer need.

**What works today:** harvesting from a cloud storage and clearing it out there,
reading Google Takeout archives, importing images from folders, finding
duplicates, tagging, browsing everything – either in the browser or as a desktop
application. Signing in, browsing, fetching, recording and the clean-up dry run
have been tried against a real Nextcloud. **Not yet tried is the actual
deletion** (`--wirklich`); whatever else is open is in
[TODO.en.md](TODO.en.md).

[![The desktop window with the image grid](docs/bilder/fenster-raster.png)](docs/bilder/README.md)

More of them: [all screenshots](docs/bilder/README.md).

## What works with which provider

This table is the most important section of this file. The three providers you
think of first when it comes to photos are, of all things, the hardest.

| Provider | list | download | **delete in the cloud** |
|---|:---:|:---:|:---:|
| Nextcloud (WebDAV) | yes | yes | **yes** |
| Dropbox | yes | yes | **yes** |
| Microsoft OneDrive | yes | yes | **yes** |
| Google **Drive** | yes | yes | **yes** |
| Box, pCloud | yes | yes | **yes** |
| iCloud **Drive** | yes | yes | **yes** |
| Proton **Drive** | yes | yes | **yes** |
| **iCloud Photos** | yes | yes | **no** |
| **Google Photos** | no | no | **no** |
| **Proton Photos** | no | no | **no** |

**Google Photos** has been closed to third-party programs since 31 March 2025.
An application now only sees the pictures it uploaded itself – your own library
is out of reach. A delete function never existed there in the first place. The
way around it is *Google Takeout*: you request the archive yourself and
WOLKENErnte processes it. Clearing out afterwards is done by hand in the browser.

**iCloud Photos** can be listed and downloaded in full, but not touched – access
is explicitly read-only. With *Advanced Data Protection* enabled, nothing works
there at all.

**Proton Photos** lives in a separate area that third-party programs cannot see.
There is currently no way in – not even an awkward one.

The evidence for each statement is in [docs/anbieter.md](docs/anbieter.md), with
a date. This situation changes quickly.

## Getting started

```
wolkenernte ernten   ~/Pictures/Archive  ~/Downloads/takeout-folder
wolkenernte erfassen ~/Pictures/Archive  ~/Downloads/takeout-folder
wolkenernte pruefen  ~/Pictures/Archive  ~/Downloads/takeout-folder
wolkenernte fenster  ~/Pictures/Archive
```

**Google's ZIP files stay packed.** A Takeout can run to hundreds of gigabytes;
unpacking it would mean holding the same collection twice on disk – exactly
when space is short. Point either at the folder holding the ZIPs or at a single
file; WOLKENErnte pulls in the remaining parts of the same export itself:

```
wolkenernte ernten ~/Pictures/Archive ~/Downloads/takeout-20260910T084500Z-001.zip
```

**That is not merely convenient.** Google splits the export with no regard for
what belongs together: an image sits in one part archive, its metadata in the
next. Read the parts separately and you lose capture date and location at every
seam – and you will not notice, because the images are there.

**The order is not a matter of taste.** First *ernten* (harvest) – images into
the archive. Then *erfassen* (record) – places, titles and albums into the
database, because those exist only in the sources and would be lost. Then
*pruefen* (verify) – proof that every image really arrived. **And only then**
may a source be deleted.

Further commands: `wolkenernte anbieter` prints the table above,
`wolkenernte bestand` the figures from the database, `wolkenernte doppelt`
searches for similar images, `wolkenernte verschlagworten` assigns keywords,
`wolkenernte aufraeumen` clears out in the cloud, `wolkenernte rclone` checks
whether cloud access is ready, and `wolkenernte zugang` manages accounts.

**If your archive was created with 0.4.1 or earlier**, every image whose date
came from the picture itself shows a time one or two hours too late – EXIF was
read as UTC instead of local time. 0.4.2 fixed that for new runs; this command
recomputes an existing archive:

```
wolkenernte uhrzeit ~/Pictures/Archive              # only look
wolkenernte uhrzeit ~/Pictures/Archive --wirklich   # and put it right
```

The first call changes nothing, it only counts. The second writes a log and can
be undone completely with `--zurueck`. Images whose date came from a Takeout
metadata file were never affected and are left alone.

`wolkenernte neuigkeiten` asks GitHub whether a newer version exists. **This is
the only network call WOLKENErnte makes to a third-party server of its own
accord** – and only when you explicitly ask for it. No call at startup, none in
the background. Nothing is sent but the request itself: no archive contents, no
identifier, no counter.

## The archive

```
Archive/
├── 2023/2023-07/IMG_1234.jpg     ordered by capture date
├── ohne-datum/IMG_5678.jpg       when none could be determined
└── .wolkenernte/
    ├── bestand.db                places, titles, albums, favourites
    └── vorschau/                 thumbnails
```

By date and not by album: an image can be in several albums but only in one
place on disk. Album membership lives in the database.

**Your pictures stay ordinary files.** No custom format, no encryption, no
directory service. Anyone who no longer has WOLKENErnte in ten years opens the
folder with any program they like.

## Backup – optional

After harvesting from a cloud and clearing it out there, your archive is often
the **only copy**. *Archiv → Sicherung anlegen oder auffrischen* copies it to a
second disk, or from the command line:

```
wolkenernte sichern ~/Pictures/Archive /media/disk/Archive-Backup
wolkenernte sichern ~/Pictures/Archive /media/disk/Archive-Backup --wirklich
```

The first call only shows what would happen. **The program demands none of
this** – there is no prompt at startup and no reminder.

**Why not just copy in the file manager?** Because a mistake lurks there that
does not show: the capture date of every image sits in the file's modification
time. A tool that does not carry timestamps over delivers a complete copy in
which every image bears today's date – and the whole ordering by year is gone.
WOLKENErnte carries them over and verifies every single one afterwards.

A second run transfers only what is new or changed. **Nothing is deleted:**
remove something from the archive by accident and you will find it in the
backup.

## Two interfaces

Both show the same thing: images as tiles, filters by year, album, keyword and
**date range**, search across filenames, titles and albums, single view with
location and capture date, video playback. They sit on the same foundation;
neither replaces the other.

**The date range comes with a calendar**: "everything between 24 and
26 December 2024", images and videos alike. Both ends are included – "up to
30 June" means all of 30 June. Images with no known capture date stay out;
their timestamp is when they were imported, which would be a wrong answer.

**`wolkenernte fenster`** opens a real window. Arrow keys to browse, Escape to
go back. Requires **PySide6** – around a hundred megabytes.

**The guide is inside the program.** *Hilfe → Google-Bilder holen* explains in
four steps how to request your collection from Google, download it and read it
in here – including what you need to know beforehand: the archive expires after
about seven days, can be downloaded five times, and every part counts.

**`wolkenernte oberflaeche`** starts a service and opens the browser, which can
display images and videos anyway, so nothing is added. **The service listens on
127.0.0.1 only** and cannot be reached from outside – it shows private photos
and has no authentication.

With 14,767 images the window is up in half a second: thumbnails load only when
visible, and both interfaces share the cache.

## Installing

**Arch and Manjaro** – from source:

```
cd verpacken/arch && makepkg -si
```

Once the package is in the AUR this gets simpler, and updates then arrive with
the rest of the system (see [verpacken/aur/](verpacken/aur/README.md)):

```
pamac install wolkenernte
```

**Everywhere else** – the core runs on Python 3.11+ with no third-party packages:

```
python3 -m wolkenernte oberflaeche ~/Pictures/Archive
```

Recommended but not required:

| Package | for |
|---|---|
| `python-pillow` | thumbnails and duplicate detection |
| `pyside6` | the desktop application (`wolkenernte fenster`) |
| `rclone` 1.75.0+ | access to cloud storage |
| `ffmpeg` | thumbnails from videos |
| `python-onnxruntime-cpu` | keywords from the image itself |

Without Pillow the web interface serves the originals – slower, but usable.
Without PySide6 only the web interface is available. Without ffmpeg videos carry
a symbol instead of a still. Without onnxruntime the keywords stay with what
date, filename and image dimensions can tell.

## Where the credentials live

In `~/.config/wolkenernte/rclone.conf`, with file mode `0600` – **not** in the
`rclone.conf` you may maintain yourself. Anyone removing WOLKENErnte takes that
one file along, and the program cannot disturb your own rclone remotes.

**What sits there is obscured, not encrypted.** rclone calls it `obscure`, and
`rclone reveal` undoes it in one line. Whoever can read the file can read the
passwords.

**It can be encrypted**, and rclone does that itself – WOLKENErnte copes:

```
rclone --config ~/.config/wolkenernte/rclone.conf config encryption set
```

After that WOLKENErnte asks for the password the first time a cloud is used,
once per run. Browsing your pictures never asks: the rclone daemon only starts
when a cloud is actually needed.

Until then the submenus "Fetch pictures from" and "Tidy up in the cloud" stay
empty, holding a single entry **"Unlock credentials …"**. It asks for the
password; after that the accounts appear in the menu. The detour is deliberate:
a dialog opening in the middle of a menu popup crashed Qt up to 0.5.1.

The password is handed over through the
process environment, not the command line – on Linux anyone can read that in
`/proc`. Undo it with `config encryption remove`.

**What this protects, and what it does not.** Not against someone sitting at
your logged-in machine: they can run rclone themselves anyway. It protects the
**disk at rest** – a stolen laptop, a discarded hard drive, a backup tape, a
`~/.config` that accidentally ends up in a cloud. There `obscure` is undone in
one line, encryption is not. And unlike the photos beside it, a credential
opens **someone else's account**.

Three things soften that:

* **For Nextcloud an app password**, not the account password. It applies to
  this program only and can be revoked on its own; with two-factor
  authentication enabled Nextcloud refuses the account password anyway.
* **For Dropbox, OneDrive, Google Drive, Box and pCloud** sign-in goes through
  OAuth. No password ever reaches the program – only a token you can revoke at
  the provider.
* **The rclone interface is sealed off.** By rclone's own documentation it is as
  powerful as shell access. Hence: `127.0.0.1` only, user and password freshly
  rolled at every start, handed over through the **process environment** – on
  Linux anyone can read a process's command line in `/proc` – and never
  `--rc-no-auth`. Three tests nail this down.

And the uncomfortable truth behind it: as long as your photo archive beside it
consists of ordinary files – and that is deliberate, see above – an encrypted
credential protects little. Whoever has the machine has the photos.

## How it is built

The core needs **no third-party packages**. Cloud access is handled by
[rclone](https://rclone.org/), which runs as its own service and is addressed
over an ordinary HTTP interface – `urllib` and `json` from the standard library
are enough for that.

This has a side effect that saves money: because the user creates their own
Google credentials, there is no need for the annual CASA security audit that
Google requires for far-reaching access scopes – 500 to 4,500 US dollars per
year, depending on the assessor.

## Licence

[MIT](LICENSE)
