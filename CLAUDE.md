# Notes for working on the Noel Lab site

Jekyll 4 site for the Noel Lab (Duke), replacing the Drupal site at https://noellab.pratt.duke.edu.
Started 2026-12-02 by Joseph Ryan; Crystal Noel (PI) asked for the Hudson Group site
(https://hudsongroup.physics.ucla.edu) as a rough template. README.md covers editing.

## Build and deploy
- Deployed by `.github/workflows/site.yml` (GitHub Actions Pages, not the classic branch build),
  so any Jekyll 4 feature is fine. The same workflow refreshes publication and geocode data first
  and commits them as github-actions[bot].
- Check a change: `bundle exec jekyll build` (or `serve`). On Joseph's Linux box the system Ruby
  has no headers (no ruby-dev), so use a conda-forge Ruby 3.3 env (`conda create -c conda-forge
  ruby=3.3 compilers make`), gems in `vendor/bundle`.
- Python scripts need only PyYAML (`scripts/requirements.txt`).

## Previews before launch
- A Cloudflare Pages + Access private preview was built and then dropped (2026-12-02): the user
  found the setup too complicated and chose to launch publicly instead.
- `.devcontainer/devcontainer.json` (Ruby 3.3 dev-container image) lets members preview in
  Codespaces: gems install on create, `jekyll serve` on port 4000 starts on attach. Not tested
  in a real codespace from here (no Docker on this machine).

## Publications pipeline (scripts/update_publications.py)
- Listed sources (decide what appears): ORCID 0000-0002-2977-2747, Scholars@Duke widgets API
  (per3373153), Google Scholar (SerpAPI or a BibTeX export; no id configured yet).
- Helper sources (link versions, fill metadata, never add papers): arXiv API, Crossref, OpenAlex
  (A5063874922). OpenAlex-only items are "candidates" because OpenAlex also lists APS meeting
  abstracts and talk recordings (the UCSB DOI 10.26081/k6nt82 is Crystal's own KITP talk, hidden
  in overrides.yml and linked from the Talks page).
- Hand fixes go in `publications/overrides.yml`, never in `_data/publications.json`.
- Outputs are rewritten only when the list changes, so weekly runs don't churn commits.
- Topic tags come from whole-word keyword matches in `_data/research.yml`.

## People, gallery, design
- One file per person in `_people/` (collection, layout `person`, URL /people/<file>/); members
  edit their own. The updater reads their front matter for bolding and writes `people: [slugs]`
  on each paper so person pages list papers automatically.
- Gallery: `_data/gallery.yml`, newest first (undated last), as justified rows: photos keep their
  shape, each row one height, read left to right (no year headings; the user wanted plain
  chronological order). Entries carry width/height so site.js can size rows before images load.
  Members upload straight to `images/gallery/` on github.com; `scripts/process_gallery.py` (run by
  the deploy workflow; Pillow + pillow-heif) dates each photo from its EXIF date (else upload
  date), resizes to 1600 px WebP, strips all metadata incl. GPS, renames YYYY-MM-DD-name.webp,
  appends a yml entry and records sizes.
- 2026-12-02 the user asked for a look less like Hudson's: Garamond serif → Instrument Sans,
  cream → cool off-white, no blue italic hero word, no "01—03" numbering. The hero accent is the
  lab's own 27-ion fluorescence strip. Footer has an AI disclosure modeled on Hudson's.
- Mitch Peaks is a Research Scientist (confirmed by the user).
- Tab icon (2026-12-02): four glowing trapped ions between two trap electrodes on a navy tile,
  replacing a plain "N" the user found ugly. `images/site/favicon.svg` plus PNG/ICO versions drawn
  by `scripts/make_icons.py` (Pillow; no SVG rasterizer on this machine).
- `other_publications:` in a person's file → `_data/personal_publications.json` (person page
  only, never the lab list). Joseph's Monroe paper (arXiv:2610.09047) lives there by request.
- Home "Recent highlight" = the newest paper with `featured: true` in overrides.yml. Since
  2026-12-09 that's Joseph's parity-measurement preprint (arXiv:2612.08274, added by an `add:`
  entry), shown with Joseph's Bloch-sphere animation (images/news/2026-12-parity-bloch.webp,
  also its news thumbnail: GIF padded to 4:3, animated WebP 720x540). Before that, Debo's
  holographic-codes paper (arXiv:2607.12047), which still carries `featured: true`.
- Home page (2026-12-03): very light blue-grey ground (`body.page-home`, #f2f5f9; Crystal asked
  for bluer, Joseph then found #e9f0f9 too blue). Order: hero, research, featured paper,
  publications, News, people band, funder logos. News is a carousel built to match the "Recent
  work" cards on joseph-m-ryan.github.io exactly (same markup and CSS values: .card, .card__media
  4:3, .badge, .section__head with .icon-btn arrows + "All news" .btn, 3 per view; Joseph rejected
  an approximation). Funder logos (`_data/funding.yml`, images/funders/) are official agency files,
  one per funder, all 60px tall on a navy band (NSF = emblem only). Exact grants live only on
  Crystal's page. Crystal's office phone was removed.
- Research areas: `images:` lists in `_data/research.yml` rendered by `_includes/slides.html`
  (click-through with dash buttons, like Hudson's hero; small/cover on home rows, large/contain on
  the Research page). Surface Sensing has Joseph's ITO-window trap SEM (Crystal found it grainy: now
  Gaussian-smoothed sigma 2.4 then a mild contrast stretch, above the info bar only, 1280 px) plus four June 2025 SEMs whose captions Claude wrote; Quantum Computation (2026-12-03): Fig. 1 of
  arXiv:2009.02398 (Sandia Phoenix trap, taken from the arXiv source's original 5877 px JPEG,
  saved at 3200 px, credited in the caption; arXiv non-exclusive license, not CC) then Joseph's
  gold chip/ion-chain photo kept byte-for-byte (credit unknown), then the two SEM panels of Fig. 4 of
  arXiv:2403.00208 (the AVS multi-junction trap paper, CC BY 4.0; rendered at the native 400 dpi
  and split; the "a)"/"b)" letters patched out with the figure's raw micrographs; credited to the
  published AVS Quantum Science 8, 023802 (2026)). That paper is tagged quantum-computation in overrides.yml at Joseph's
  request. Integrated Tech still waits for
  new images. Crystal (2026-12-03) wants Quantum Computation to show a circuit or similar from
  the Gold system and Integrated Tech a Tidy3D snapshot of Tom's TFLN design; both need files. Don't name an include parameter `size`
  (`include.size` is the parameter count).
- Home hero (2026-12-04): two group photos (Dec 2026, atrium stairs) as a slides.html click-through
  (`variant="hero"`, 4:3), listed in `_data/home.yml`; the first is also the og:image. The older
  portrait group photo (hero-lab.webp) stays in the gallery.
- Announcements (2026-12-15): `_data/announcements.yml` → navy band above the home hero (and the
  Contact page with `contact: true`), hidden by Liquid after `until`; weekly Monday rebuild means up
  to a week of lag. First one: Crystal's IC postdoc fellowship call (ORISE link), until 2027-01-01,
  also a news item.
- News items announcing a paper carry `type: paper` (home card badge "Paper").
- Avoid "small team" wording (user asked). The AI disclosure deliberately has no "please
  verify" sentence.

## Security (set up 2026-12-02 at the user's request)
- Repo: ruleset "Protect main" (no deletion, no force-push), secret scanning + push
  protection, Dependabot alerts + security updates, `.github/dependabot.yml` (monthly, grouped).
- Code: CSP meta in production builds (no inline styles/scripts allowed: use classes), SRI on
  jsdelivr scripts and the world-atlas fetch, `| escape` on database-sourced fields,
  `safe_url()` in the updater keeps only http(s) links.
- Still the user's to do (needs org owner; token lacks admin:org): everyone turns on 2FA then the
  org requires it; reduce owners to Joseph + Crystal and give others Write via a "lab" team.

## Search engines (2026-12-04)
- Site was not showing on Google two days after launch. Added `sitemap.xml` and `robots.txt`
  (Liquid, no plugin; `sitemap: false` keeps a page out), canonical + og:url on every page, and
  ResearchOrganization JSON-LD on the home page (a data block, so the CSP allows it).
- The old Drupal home page is only a "we've moved" notice (HTTP 200, canonical to itself), not a
  301. Left for the user/Pratt IT: a real 301 (or the DNS move), links from Duke pages.
- Old-URL links found 2026-12-04: Scholars@Duke "Lab Page" (per3373153; the ECE, Pratt, Physics,
  Fitzpatrick and QACTI profiles probably copy it), ORCID "Group Website", joseph-m-ryan.github.io.
- Google Search Console (URL-prefix property noel-lab-duke.github.io) is verified by both
  `google235335da40b36b30.html` (root, keep byte-for-byte) and a meta tag on the home page. Don't
  remove either, or the property loses verification.

## Talks map
- `_data/talks.yml` → `assets/js/talks-map.js` (D3 7.9.0 + topojson-client 3.1.0 + world-atlas
  2.0.2 from jsdelivr). Coordinates come from `_data/geocodes.yml`, filled by
  `scripts/geocode_talks.py` (Nominatim, 1 req/s).
- The seeded talks came from the old site's news posts and Joseph's CV; Crystal's invited talks
  (23) came from her CV (files/cv-crystal-noel.pdf, Oct 2026), with month-level dates
  (`approx: true`). `location: "Online"` talks are listed but not mapped.

## Open items
- The 27-ion image (images/research/quantum-computation.webp, also the home hero strip) came
  from the old Drupal site's Quantum Computation banner with no credit; who took it is unknown.
  Confirm with Crystal it's the lab's own image.
- Hosted at github.com/noel-lab-duke/noel-lab-duke.github.io (org created by Joseph 2026-12-02, free plan) → https://noel-lab-duke.github.io. Goal: point noellab.pratt.duke.edu at it (needs Pratt IT DNS change).
- **Public since 2026-12-02** (user's call). To take it offline again: make the repo private
  (GitHub refuses to switch off Pages directly for an <org>.github.io repo) and disable the
  "Update and deploy site" workflow.
- Contact page "Joining the lab": revised per Crystal (2026-12-03): programs kept with links to the
  ECE PhD and Physics graduate pages, no "email Crystal" lines, undergrads pointed to MUSER.
- Google Scholar profile id for Crystal not known yet (Scholar blocks scripted lookups).
