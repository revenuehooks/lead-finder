# Lead finder

This tool finds local businesses on Google Maps through Apify, and saves them to a CSV file. It also reads each business's own website for a shared email address, such as `info@`. It works for any kind of business, in any country.

Run every command from the folder that holds this file. Run one command at a time.

## Set up

Needs Python 3.11 or newer.

Mac or Linux:

1. `python3 --version`
2. `python3 -m venv .venv`
3. `.venv/bin/python -m pip install -r requirements.txt`
4. If there is no `.env` file: `cp .env.example .env`

Windows:

1. `py --version`
2. `py -m venv .venv`
3. `.venv\Scripts\python -m pip install -r requirements.txt`
4. If there is no `.env` file: `copy .env.example .env`

Never copy over a `.env` that already exists. It may hold the person's key.

Then ask the person to do this themselves:

1. Make a free account at https://apify.com. Copy the API token from its settings.
2. Open `.env`, put the token straight after `APIFY_TOKEN=`, and save the file.

The commands below are for Mac and Linux. On Windows, write `.venv\Scripts\python` instead of `.venv/bin/python`.

## Run

```
.venv/bin/python lead_finder.py "coffee shop" --where "Austin, Texas" --count 5
```

The tool shows the most it can cost and asks before it spends. The person must answer that question. Start with a small `--count`.

| Option | What it does | Example |
| --- | --- | --- |
| one or more names (required) | kinds of business, in any language | `"coffee shop" "tea room"` |
| `--where` (required) | the place, in any language | `--where "Lima, Perú"` |
| `--language` | short code for the language of the results. Default `en` | `--language es` |
| `--count` | how many you want, 1 to 200. Default 20 | `--count 40` |
| `--need-website` | only businesses with a website | `--need-website` |
| `--min-reviews` | leave out businesses with fewer reviews | `--min-reviews 50` |
| `--max-reviews` | leave out businesses with more reviews | `--max-reviews 300` |
| `--min-rating` | leave out businesses rated lower | `--min-rating 4.5` |
| `--skip` | a text file of names to leave out, one on each line | `--skip chains.txt` |
| `--out` | the file to write. Default `leads.csv` | `--out lima.csv` |
| `--yes` | spends without asking. See below | `--yes` |

Put the kinds of business first, straight after `lead_finder.py`.

## Never do this

- Never print, repeat or commit the token, or anything in `.env`. Never ask for it in the chat.
- Never spend money without the person's clear yes to the amount shown.
- Never add `--yes` on your own. Use it only when the person asks for it by name. Never type `y` for them.
- Never run a failed search again without asking. The first one may have used credit.
- Never overwrite or delete a results file, or commit one.
- Never change the code to collect named people's email addresses.

## Tests

1. `.venv/bin/python -m pip install -r requirements-dev.txt`
2. `.venv/bin/python -m pytest`

The tests use pretend services. They need no key and cost nothing.

## Errors and fixes

| What you see | What to do |
| --- | --- |
| `No Apify token found` | The person puts the token in `.env`. See Set up. |
| `Apify didn't accept your token` | The person copies the token again, with no spaces. |
| `Apify turned this down` | The person checks their credit and token in Apify. |
| `Apify couldn't do this search` | Check `--where` and `--language`. The person checks their runs in Apify. Ask before trying again. |
| `Apify didn't answer properly` | Stop. The person checks their runs in Apify first. |
| `--language must be a short code` | Use a code such as `es`, `ja` or `pt-BR`, not a full word. |
| `invalid float value` | Write `4.5`, not `4,5`. |
| `Saved 0 businesses` | Use a wider place, a simpler name or fewer filters. |
| `unsupported operand type(s) for` | Python is too old. Install 3.11 or newer, delete `.venv` and set up again. |
| Excel shows one column | In Excel choose Data, then From Text/CSV. |
| `python3: command not found`, or `py` is not recognized | Install Python from python.org. Open a new terminal. On Windows, also try `python` instead of `py`. |
| `ensurepip is not available` (Linux) | Run `sudo apt install python3-venv`, then make `.venv` again. |
| `No such file or directory: 'requirements.txt'` | You are in the wrong folder. Go to the folder that holds this file. |
| `No module named ...` | Use the Python inside `.venv`, and run setup step 3 again. |
| `Can't read .env` | Save the file again as plain text, with the encoding set to UTF-8. |
| `.env` is there but the key isn't found | Check the file isn't really called `.env.txt`. Check nothing is before the key's name on its line. |
| `already exists` | Choose another name with `--out`. Don't delete the old file unless the person asks. |
| `there's no folder to put ... in` | Make the folder first, or choose another `--out`. |
| `This question needs a person` | Nothing was spent. Ask the person to run the same command in their own terminal. |
| A quote mark error, or the terminal waits with `>` | Use straight quotes `"`, not curly ones. |
