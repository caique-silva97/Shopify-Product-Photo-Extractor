# Shopify Product Photo Extractor

Downloads product photos from any Shopify store and sorts them into folders by
product and colour variant, with consistent file names. Store and collection are
passed at runtime — nothing is hardcoded.

Built to replace a manual job: pulling several hundred images off a catalogue,
creating a folder per product and per colour, and renaming every file by hand.

## How it works

Shopify stores expose their catalogue as public JSON:

```
https://<store>/collections/<collection>/products.json?limit=250
```

That endpoint returns titles, variants, colour options and image URLs, so there
is no HTML parsing, no headless browser and no lazy-loading to work around. If a
store doesn't answer there, it isn't Shopify (or the endpoint is disabled) and
this script won't help.

Stripping the CDN's size parameters from an image URL returns the master file
rather than the resized version the browser loads. Masters of 3000×4000 are
common.

## Output

```
PHOTOS CANRAE/
├── JACOB - METAL EDITION/
│   ├── JACOB-METAL-EDITION_01.jpg          # angles, details, packaging
│   ├── JACOB-METAL-EDITION_02.jpg
│   ├── Black Lenses - Silver Frame/
│   │   └── JACOB-METAL-EDITION_BLACK-LENSES-SILVER-FRAME_01.jpg
│   └── Mirrored Red Lenses - Metal Grey Frame/
│       └── JACOB-METAL-EDITION_MIRRORED-RED-LENSES-METAL-GREY-FRAME_01.jpg
├── JACOB/
│   └── Black Lenses - Gold Frame/
└── _manifest.csv
```

A few rules worth knowing, since they came out of real catalogue quirks:

- Folders use the **full product title**. `ARCHIVE - 01` and `ARCHIVE - 02` are
  different products; splitting on the hyphen would collapse them into one folder.
- Photos tied to a colour go in that colour's subfolder. Photos that belong to no
  particular colour stay at the product's root.
- Grouping follows the colour option, not the variant title. Options that don't
  change the photo — lens type, prescription — would otherwise double the folders.
- Slashes in a colour name (`Black Lenses / Silver Frame`) become ` - `, since
  Windows reads them as a path separator.
- Numbering follows the store's own image order, so `_01` is the product's
  primary photo.

## Usage

```bash
pip install -r requirements.txt

# check first — reports products, colours and resolutions without downloading
python pic_extraction.py --store mystore.com --collection some-collection --dry-run

# visual check — writes _audit.html with thumbnails and the colour assigned to each
python pic_extraction.py --store mystore.com --collection some-collection --audit

# download
python pic_extraction.py --store mystore.com --collection some-collection
```

`--store` takes a bare domain, a full URL, or even a collection link. Without
`--collection` it defaults to `all`, the whole catalogue.

Interrupted? Run the same command again — existing files are skipped.

To avoid repeating the arguments:

```bash
export SHOPIFY_STORE="mystore.com"
export SHOPIFY_COLLECTION="some-collection"
python pic_extraction.py
```

On Windows PowerShell, `$env:SHOPIFY_STORE = "mystore.com"`.

### Options

| Flag | |
|---|---|
| `--store <domain>` | Shopify store. Required, or set `SHOPIFY_STORE` |
| `--collection <handle>` | Collection handle, defaults to `all` or `SHOPIFY_COLLECTION` |
| `--out <path>` | Destination directory |
| `--folder <name>` | Main folder name, defaults to `PHOTOS <STORE>` |
| `--dry-run` | Report products, colours and resolutions; download nothing |
| `--audit` | Write `_audit.html` for visual checking |
| `--width 2000` | Ask the CDN for a resized version instead of the master |
| `--short-names` | Leave the colour out of the file name |
| `--colors-only` | Skip photos not tied to a colour |
| `--all` | Don't filter items prefixed `Accessory:` |

The collection handle is the part of the site URL after `/collections/`.

## Reports

`_manifest.csv` has one row per image — product, colour, file name, dimensions,
source URL and download status. Useful for checking the result and for retrying
whatever failed.

`_audit.html` is a contact sheet: every thumbnail with the colour the script
assigned to it. Opens in a browser and makes the mapping verifiable in a couple
of minutes, before committing to a few GB of downloads.

## Files

| | |
|---|---|
| `pic_extraction.py` | The extractor |
| `classificador.py` | Separate helper that sorts eyewear catalogues into products vs. accessories, using `product_type`, tags and title patterns. Written for a different store and not imported by the extractor. |

## Notes

Masters of 3000×4000 (12 MP) are normal, so a full collection can run to several
GB. `--dry-run` prints an estimate before you commit to it.

Requests are paced — 1s between catalogue pages, 0.3s between downloads. Lowering
those invites HTTP 429.

The images belong to the stores that publish them. This repository contains only
the code; no images are committed. Whoever runs it is responsible for having the
right to use what it downloads.

## Requirements

Python 3.8+ and `requests`.