# Lead finder

Finds local businesses on Google Maps and saves them as a spreadsheet: name, phone, address, website, rating, and the contact email each one publishes on its own website.

It keeps shared addresses such as `info@` and `hello@`. It leaves out named people's addresses, even when a website lists them.

## What it costs

The tool is free. The searching is done by [Apify](https://apify.com), using your own account. In December 2026 Apify's free plan came with US$5 of credit a month and needed no card. The tool shows the most a search can cost, sends Apify that limit, and asks before it starts. Asking for 20 businesses sets a limit of about US$0.12, or US$0.24 with filters.

## Set it up

You need [Python](https://www.python.org/downloads/) 3.11 or newer. To see which you have, open a terminal and run `python3 --version` (on Windows, `py --version`). After installing Python, open a new terminal.

1. On this page, press **Code**, then **Download ZIP**, and unzip it.
2. Open a terminal in the folder that holds `requirements.txt`. On Windows, that can be a folder inside a folder of the same name. On a Mac, right-click the folder and choose **New Terminal at Folder** (it may be under **Services**). On Windows, open the folder, right-click an empty space and choose **Open in Terminal**.
3. Install what it needs.

   Mac or Linux:

   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   Windows:

   ```
   py -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

On Windows, write `.venv\Scripts\python` wherever you see `python` below. On a Mac or Linux, run `source .venv/bin/activate` again each time you open a new terminal.

4. Make a free [Apify](https://apify.com) account. In its settings, find your API token and copy it.
5. Make a file called `.env`, put your token straight after `APIFY_TOKEN=`, and save it. Keep that file to yourself.

   Mac:

   ```
   cp .env.example .env
   open -e .env
   ```

   Windows:

   ```
   copy .env.example .env
   notepad .env
   ```

   Linux: run `cp .env.example .env`, then open `.env` in any text editor.

## Use it

```
python lead_finder.py "coffee shop" --where "Austin, Texas"
```

Type `y` when it asks about spending. The results are in `leads.csv`, which opens in Excel, Numbers or Google Sheets. If Excel puts everything in one column, open an empty sheet, choose **Data**, then **From Text/CSV**, and pick the file.

It works for any place Google Maps covers, in any language. `--language` sets the language of the results:

```
python lead_finder.py "peluquería" --where "Lima, Perú" --language es --out lima.csv
```

You can search for several kinds at once, and be choosy:

```
python lead_finder.py "coffee shop" "tea room" --where "Leeds, UK" --count 40 --need-website --min-reviews 50 --max-reviews 300 --min-rating 4 --skip chains.txt --out leeds.csv
```

`chains.txt` is your own list of names to leave out, one on each line. Make it first, in the same folder, or leave out `--skip chains.txt`. `python lead_finder.py --help` lists everything.

## Good to know

- The tests use a pretend Apify. This version hasn't been run against the real one yet, so start with a small search.
- It knows words like "info" and "contact" in many languages, but not all. An empty email means none was found, not that there is none.
- Phone numbers that start with `+` get a `'` in front, so a spreadsheet doesn't treat them as a sum.
- Rules on contacting businesses differ by country. Check yours, and Google's and Apify's terms, before you use the list.

## Use it with an AI coding assistant

Open this folder in your editor and ask your assistant to read [AGENTS.md](AGENTS.md) and set the tool up. Type your token into `.env` yourself. Never paste it into a chat.

## Tests

`python -m pip install -r requirements-dev.txt`, then `python -m pytest`. They use pretend services, so they cost nothing and send nothing.

## Licence

[MIT](LICENSE). Free to use, change and share, with no warranty.

Made by [Revenue Hooks](https://revenuehooks.com).
