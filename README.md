# Gujarat Recruitment Alerts · ગુજરાત ભરતી સૂચનાઓ

A small Python tool for turning official Indian government recruitment pages and RSS/Atom feeds into a Gujarati-language recruitment digest. It keeps the notice title as published, links to the official website, and remembers links already reported. No accounts, credentials, or third-party packages are needed.

## Try it

Use Python 3.10 or newer:

```sh
python3 alerts.py --demo
python3 -m unittest discover -s tests -v
```

The demo runs offline. Its example notice is fictional.

## Connect an official feed

Start with the included official Ahmedabad district and UPSC listings:

```sh
python3 alerts.py --sources sources.example.json --dry-run
python3 alerts.py --sources sources.example.json
```

For more sources, copy the example to `sources.json`. Add an actual official RSS or Atom URL with `format` set to `feed`. On feeds that also publish results or other updates, set `keywords` to a list of words such as `["ભરતી", "recruitment", "vacancy"]`; omit the field to show every notice. A regular homepage is not a feed.

The first live run prints notices currently visible at the configured sources, not only notices published today. Later runs report only unseen notices. State is stored locally in `.alert-state.json`. Run one process per state file. Revisions at the same URL and with the same identity may not be flagged. Source failures are shown separately and cause exit status 1 even if another source succeeded.

**Coverage:** Ahmedabad district and UPSC are included; this is not statewide or all-India coverage. The UPSC entries link to the official listing; match the advertisement number there. [Gujarat OJAS](https://ojas.gujarat.gov.in/) is not connected and should be checked separately. The tool does not publish to Telegram, auto-apply, or infer eligibility or vacancy numbers.

**ગુજરાતીમાં:** નમૂનો જોવા માટે `python3 alerts.py --demo` ચલાવો. અમદાવાદ અને UPSCની સૂચનાઓ માટે ઉપરનું ઉદાહરણ ચલાવો. અરજીની તારીખ અને લાયકાત સત્તાવાર જાહેરાતમાંથી ચકાસો.
