# Noel Lab website

The Noel Lab's website at Duke. It's a plain [Jekyll](https://jekyllrb.com/) site on GitHub
Pages: almost everything you'd want to change is a YAML file in `_data/`, and you can edit it
right on github.com (open the file, click the pencil, "Commit changes"). The site rebuilds itself
a minute or two later. Check progress on the **Actions** tab.

## What to edit

| To change… | Edit |
|---|---|
| Your own page (bio, photo, interests, links) | your file in `_people/`, photo in `images/people/` |
| People joining or leaving | add a file to `_people/` (copy one); for alumni set `alumni: true` |
| News | `_data/news.yml`, photos in `images/news/` |
| Funding acknowledgements (home page) | `_data/funding.yml` |
| Gallery | upload photos to `images/gallery/` (dated, resized and stripped of GPS automatically); captions in `_data/gallery.yml` |
| Talks and posters (the map) | `_data/talks.yml` |
| Research areas (text, images, publication tags) | `_data/research.yml` |
| Publications | Nothing, usually. See below |
| Home page text | `index.html` |
| Contact / joining | `contact.html` |
| Address, nav bar, site title | `_config.yml` |

Each data file starts with a comment that lists its fields. Copy an existing entry and change it.

### Your page

Everyone in the lab has a page at `/people/<your-name>/`, built from `_people/<your-name>.md`.
The top of the file (between the `---` lines) holds your title, photo, email, links and
interests; everything below it is your bio, written in Markdown. Your papers and talks are
added to your page automatically. Each page ends with an "edit this page on GitHub" link.

### Adding a talk

Add an entry to `_data/talks.yml` with `date`, `speaker`, `type`, `title`, `event` and
`location` ("City, State" or "City, Country"). The map pin appears automatically: the build
looks up the coordinates and saves them in `_data/geocodes.yml`. If a pin lands in the wrong
place, fix its numbers there.

## Publications are automatic

Every Monday (and on every push) the workflow runs `scripts/update_publications.py`, which:

1. reads the papers on Crystal's **ORCID**, **Scholars@Duke** and **Google Scholar** profiles;
2. looks each one up on **arXiv** and **Crossref**, and checks **OpenAlex**, to connect preprints
   to their published versions and fill in full author lists, journals and abstracts;
3. merges duplicates (same DOI, same arXiv id, an arXiv entry that names its journal DOI, or
   near-identical titles with shared authors), keeping the journal version's details plus the
   arXiv link;
4. writes `_data/publications.json` for the site, and `publications/report.md`, which lists
   every paper with the records that were merged into it.

A paper appears only if it's on one of Crystal's three profiles. Papers that only OpenAlex knows
about are listed as *candidates* in the report.

**If something is wrong** (a paper is missing, shows twice, has a bad title, or shouldn't be
there), don't edit the JSON. Add a line to `publications/overrides.yml` (`hide`, `merge`,
`include`, `edit` or `add`; the file explains each) and run the workflow from the Actions tab.

To show a paper in the home page's "Recent highlight", give it `featured: true` (and optionally
an `image:`) in the `edit:` section of `overrides.yml`.

### Google Scholar

Google Scholar has no API and blocks automated requests, so it's read in one of two ways:

- **Automatically**: put the profile id (`scholar.google.com/citations?user=THIS`) in
  `publications/sources.yml` and add a `SERPAPI_KEY` repository secret from
  [serpapi.com](https://serpapi.com) (the free plan covers this easily).
- **By hand**: on the profile, tick the select-all box, choose Export → BibTeX, and save the file
  as `publications/google-scholar.bib`.

Either way, Scholar entries are merged with the other sources like everything else.

## Previewing the site

### Just edit on github.com

You don't need a preview for small changes: open the file on github.com, click the pencil
icon, edit, and **Commit changes**. The live site updates a minute or two later (watch the
**Actions** tab).

### In your browser, with live editing: GitHub Codespaces

1. On the repo's page on github.com, click the green **Code** button → **Codespaces** →
   **Create codespace on main**.
2. Wait a few minutes the first time while it installs everything. When the site is ready, a
   notification in the corner offers **Open in Browser**; click it. (Or open the **Ports** tab
   at the bottom and click the globe icon next to port 4000.) Only you can see this preview.
3. Edit files in the codespace's file list, save, and refresh the preview tab. To keep your
   changes, commit them from the **Source Control** panel (the branch icon on the left).
4. When you're done, stop the codespace at [github.com/codespaces](https://github.com/codespaces)
   (⋯ → Stop codespace). Personal accounts get a free monthly allowance; a stopped codespace
   doesn't use it up.

Reopening a stopped codespace starts the preview again automatically. The setup lives in
`.devcontainer/devcontainer.json`.

### On your own computer

With Ruby 3.x and Bundler (on a Mac, the built-in Ruby is too old; use Homebrew or conda):

```bash
bundle install
bundle exec jekyll serve
```

Then open http://localhost:4000. To refresh publications locally: `pip install pyyaml`, then
`python scripts/update_publications.py`.

## Security

- Only members of the noel-lab-duke organization can change the site. `main` can't be
  force-pushed or deleted (repo Settings → Rules), so its history can't be wiped.
- GitHub secret scanning with push protection is on: a commit containing a password or API key
  is refused. Never put keys in files; use repository secrets.
- Dependabot opens a monthly pull request with updates to the GitHub Actions and Ruby gems
  (`.github/dependabot.yml`), and security fixes as soon as they're known. An owner merges them.
- Pages tell browsers to load scripts only from this site and cdn.jsdelivr.net, styles only from
  this site and Google Fonts (a Content-Security-Policy in `_layouts/default.html`, production
  builds only). Don't add inline `style="…"` or `<script>` code to pages; use `assets/css/site.css`
  and `assets/js/`.
- The talks map's outside files carry integrity hashes (`talks.html` and the `data-world-integrity`
  attribute). If you change a version, update its hash:
  `curl -s URL | openssl dgst -sha384 -binary | openssl base64 -A` and prefix `sha384-`.
- Text from publication databases is escaped before it goes on a page, and only http(s) links
  are kept.

## How it's put together

- `_layouts/default.html`, `_layouts/person.html` (each person's page), `_includes/` (header,
  footer, one publication entry), and one HTML file per page (`index.html`, `research.html`,
  `people.html`, `publications.html`, `talks.html`, `news.html`, `gallery.html`, `contact.html`).
- `assets/css/site.css`: all styles, no build step. Colors are Duke brand colors, defined at
  the top.
- `assets/js/site.js`: menu, abstract buttons, publication search and filters, gallery viewer.
  `assets/js/talks-map.js`: the talks map, drawn with [D3](https://d3js.org) on
  [Natural Earth](https://www.naturalearthdata.com/) data.
- `.github/workflows/site.yml`: updates the data, builds the site, and publishes it.
- `_redirects/`: forwards old Drupal addresses such as `/research/quantum-computation`.

The design takes inspiration from the [Hudson Group](https://hudsongroup.physics.ucla.edu/)
site at UCLA.
