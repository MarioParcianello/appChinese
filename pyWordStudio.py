############################################################
# pyWordStudio.py
#
# Single program, single GUI, two panels:
#
# LEFT  - Gestione del dizionario e delle parole:
#         read a word from the database (by key or by hanzi),
#         edit the base fields and the 35 detail rows, add
#         the skeleton rows (TR / USE), update the word. Before the update
#         the program checks that there is only one english translation
#         (TR / EN) in the detail rows: if there are more, the update is
#         refused with an error; if there is exactly one, its data is used
#         to populate the 'meaning' field of the word.
#
# RIGHT - Words from API:
#         ask the meaning of a word to DeepSeek, Mistral Large,
#         Mistral 5 Flash and Kimi (Moonshot), in parallel threads. Every
#         model has an 'active' checkbutton, so it is possible to
#         decide time by time which models are asked. The answers
#         are shown in four windows of the GUI and are also
#         printed on the console.
#
# The API keys are read from the text files Deepseek.txt, Mistral.txt
# and Kimi.txt, in the same folder of this program
# (one file for each key, one single line).
# The database is appChina.db: first the folder of this program
# is checked, then the historical position c:/appChinese.
############################################################


############################################################
# import section
############################################################

import os
import queue
import sqlite3
import sys
import threading
import traceback

# Importing tkinter
import tkinter as tk
from tkinter import ttk, messagebox

# Additional library to avoid blur text in windows (only on Windows)
if sys.platform == "win32":
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

# Importing what is necessary to use the DeepSeek API
try:
    from openai import OpenAI
    openai_sdk_ok = True
except ImportError:
    openai_sdk_ok = False

# Importing what is necessary to use the Mistral API
try:
    from mistralai.client import Mistral
    mistral_sdk_ok = True
except ImportError:
    mistral_sdk_ok = False


############################################################
# constants
############################################################

# folder of this program: the key files are looked for here,
# so it does not matter from which folder the program is started
PROGRAM_DIR = os.path.dirname(os.path.abspath(__file__))

# the database is looked for first in the folder of this program,
# then in the historical position c:/appChinese
DB_CANDIDATES = [
    os.path.join(PROGRAM_DIR, "appChina.db"),
    "c:/appChinese/appChina.db",
]

DEEPSEEK_KEY_FILE = "Deepseek.txt"
MISTRAL_KEY_FILE = "Mistral.txt"
KIMI_KEY_FILE = "Kimi.txt"

# Kimi (Moonshot) model. The Moonshot API is compatible with the
# OpenAI SDK, so the same library used for DeepSeek is used, with
# a different base_url. If the key comes from the Chinese platform
# (platform.moonshot.cn), set KIMI_BASE_URL to
# "https://api.moonshot.cn/v1" instead.
KIMI_MODEL = "kimi-k3.2-flash"
KIMI_BASE_URL = "https://api.moonshot.ai/v1"

# Mistral models: both use the same key file Mistral.txt.
# - MISTRAL_MODEL: Mistral Large (mistral-large-latest)
# - MISTRAL5_MODEL: Mistral 5 Flash (mistral-5-flash), new Mistral 5
#   series in preview, chosen for the translation work because rare
#   chinese characters need the bigger model of the series
MISTRAL_MODEL = "mistral-large-latest"
MISTRAL5_MODEL = "mistral-5-flash"

# timeout of every API request, in seconds: if a model is slow
# or does not answer at all, the request is abandoned after this
# time and an error is shown instead of waiting forever
API_TIMEOUT = 60

# request used for both DeepSeek and Mistral,
# so that the two answers can be compared
MEANINGS_REQUEST = (
    "give me the pinyin and the most common translations into english, italian, "
    "russian, spanish, french and german "
    "of a chinese word. "
    "Use a different line for each language. "
    "Use only plain text in the answer (no bold characters). "
    "Do not add the russian translitteration. "
    "For the english verbs use the infinitive tense (to ...), so that it is "
    "possible to understand if a translation is a verb or something else. "
    "Put all the translations for each language in a line, separated by commas. "
    "Try to give me a single translation for each language. If there are more "
    "possible translations, please give me only the 4-5 more common translations."
)

# request used for the "interesting things" question,
# asked to both DeepSeek and Mistral
INTERESTING_REQUEST = (
    "Tell me if there is something interesting about a chinese word. "
    "Can it be split in shorter words? "
    "Please answer me using the English language."
)

# rows added by the skeleton buttons: (type, lang, data);
# every row is added in the first free line of the detail frame
SKELETON_TR = [
    ("TR", "IT", ""),
    ("TR", "RU", ""),
    ("TR", "ES", ""),
    ("TR", "FR", ""),
    ("TR", "GE", ""),
    ("HSK2", "XX", "9"),
    ("HSK3", "XX", "9"),
]

SKELETON_USE = [
    ("USE", "EN", ""),
    ("USE", "IT", ""),
    ("USE", "RU", ""),
    ("USE", "ES", ""),
    ("USE", "FR", ""),
    ("USE", "GE", ""),
]

# types and languages of the detail rows that are saved in word2
WORD2_TYPES = ['OLD', 'TR', 'TR2', 'TR3', 'ALTPINYIN', 'MW',
               'HSK2', 'HSK3', 'PLACE', 'ELEMENT']
WORD2_LANGS = ['EN', 'IT', 'RU', 'ES', 'FR', 'GE', 'XX']

# rows of the detail frame
DETAIL_ROWS = 35


############################################################
# helper functions: key files, database
############################################################

def read_api_key(file_name):
    """Read the API key from a text file in the same folder of this program."""

    key_file = os.path.join(PROGRAM_DIR, file_name)

    if not os.path.exists(key_file):
        raise FileNotFoundError("Key file not found:\n" + key_file)

    with open(key_file, "r", encoding="utf-8") as f:
        key = f.read().strip()

    if not key:
        raise ValueError("The key file is empty:\n" + key_file)

    return key


def db_connect():
    """Open a connection to the appChina.db database."""
    for db_file in DB_CANDIDATES:
        if os.path.exists(db_file):
            return sqlite3.connect(db_file)
    raise FileNotFoundError("Database not found in:\n" +
                           "\nnor in:\n".join(DB_CANDIDATES))


############################################################
# LEFT PANEL: management of the words in the database
############################################################

# placeholder for a future function
def database_to_memory():
    print('database to memory')


def clean_word():
    entryBaseWordKey.delete(0, tk.END)
    entryBaseWordHanzi.delete(0, tk.END)
    entryBaseWordPinyin.delete(0, tk.END)
    entryBaseWordMeaning.delete(0, tk.END)
    entryBaseWordFrequency.delete(0, tk.END)
    entryBaseWordWorked.delete(0, tk.END)
    # the 35 lines in the frame
    for i in range(0, DETAIL_ROWS):
        entryDetailType[i].delete(0, tk.END)
        entryDetailLang[i].delete(0, tk.END)
        entryDetailData[i].delete(0, tk.END)
    textWordError.config(text='')
    textWordNote.config(text='')


############################################################
# Skeletons
############################################################

def fill_skeleton_rows(rows_to_fill):
    """Add predefined (type, lang, data) rows in the first free lines of the frame."""

    next_free = 0
    for type_text, lang_text, data_text in rows_to_fill:
        # find the first free row: type, lang and data all empty
        while (next_free < DETAIL_ROWS
               and (entryDetailType[next_free].get().strip()
                    or entryDetailLang[next_free].get().strip()
                    or entryDetailData[next_free].get().strip())):
            next_free = next_free + 1
        if next_free >= DETAIL_ROWS:
            print('no free rows left in the detail frame')
            break
        entryDetailType[next_free].insert(0, type_text)
        entryDetailLang[next_free].insert(0, lang_text)
        entryDetailData[next_free].insert(0, data_text)
        print('skeleton row added in line ' + str(next_free))
        next_free = next_free + 1


def skeleton():
    print('*** command - add skeleton data (TR)')
    fill_skeleton_rows(SKELETON_TR)


def skeletonUSE():
    print('*** command - add skeleton data (USE)')
    fill_skeleton_rows(SKELETON_USE)


############################################################
# edit one detail line: keep the first and the last translation
############################################################

def edit_word(param):
    # get the text
    text_to_edit = entryDetailData[param].get()
    # split the text into single translations
    words = text_to_edit.replace(";", ",").split(",")
    # remove leading/trailing spaces and empty items
    words = [w.strip() for w in words]
    words = [w for w in words if w != ""]
    # keep just the first and the last translation
    if len(words) == 0:
        text_to_edit = ""
    elif len(words) == 1:
        text_to_edit = words[0]
    else:
        text_to_edit = words[0] + " / " + words[-1]
    # delete old string and insert new one
    entryDetailData[param].delete(0, tk.END)
    entryDetailData[param].insert(0, text_to_edit)


############################################################
# find a word (by wordkey or by simplified hanzi)
############################################################

def read_word(field):
    print('*** command - read a chinese word using the ' + field)
    errorLabel.config(bg='#AAAAAA')
    errorLabel.config(text=' --- ')

    # Clean the frame
    clean_word()

    # get the value to find
    valueToFind = textWord.get()
    if not valueToFind.strip():
        textWordError.config(text='**** insert a word *****')
        print('Done!')
        return

    conn = None
    try:
        conn = db_connect()
        cur = conn.cursor()

        # generate the sql, the value is passed as a parameter
        mySQL = 'Select wordkey, simplified, pinyin, text, frequency, worked from word1 where ' + field + ' = ?;'
        rows = cur.execute(mySQL, (valueToFind,)).fetchall()

        if len(rows) == 0:
            print('word not found')
            textWordError.config(text='**** value not found *****')
        elif len(rows) > 1:
            textWordError.config(text='**** ambiguos value *****')
            # list the conflicting keys, starting from row 2 of the frame
            rowcount = 2
            for row in rows:
                if rowcount >= DETAIL_ROWS:
                    break
                entryDetailType[rowcount].insert(0, "key value ->")
                entryDetailLang[rowcount].insert(0, row[0])
                entryDetailData[rowcount].insert(0, row[3])
                rowcount = rowcount + 1
        else:
            textWordError.config(text='* ok *')
            row = rows[0]
            myKey = row[0]
            hanziWord = row[1]
            entryBaseWordKey.insert(0, row[0])
            entryBaseWordHanzi.insert(0, row[1])
            entryBaseWordPinyin.insert(0, row[2])
            entryBaseWordMeaning.insert(0, row[3])
            entryBaseWordFrequency.insert(0, row[4])
            entryBaseWordWorked.insert(0, row[5])

            # additional information
            mySQL = 'Select type, lang, data from word2 where wordkey = ? order by type, lang;'
            rowcount = 0
            for row in cur.execute(mySQL, (myKey,)):
                print(row)
                if rowcount >= DETAIL_ROWS:
                    break
                entryDetailType[rowcount].insert(0, row[0])
                entryDetailLang[rowcount].insert(0, row[1])
                entryDetailData[rowcount].insert(0, row[2])
                if row[0] == 'OLD' and row[2] == hanziWord:
                    textWordNote.config(text='old hanzi equal to new hanzi')
                rowcount = rowcount + 1

    except Exception as e:
        print("error in read_word")
        traceback.print_exc()
        errorLabel.config(bg='#FFAAAA')
        errorLabel.config(text=f'An error occurred: {e}')
    finally:
        if conn is not None:
            conn.close()

    print('Done!')


############################################################
# update the word
############################################################

def update_word():
    errorLabel.config(bg='#AAAAAA')
    errorLabel.config(text=' --- ')
    print('*** command - update word')

    # without a wordkey there is nothing to update
    upd_wordkey = entryBaseWordKey.get()
    if not upd_wordkey.strip():
        errorLabel.config(bg='#FFAAAA')
        errorLabel.config(text='missing wordkey: nothing updated')
        return

    # check the english translations (rows with type TR and lang EN)
    # in the detail frame: there must be at most one of them.
    # If there are more, the update is refused with an error.
    en_rows = []          # frame rows with a TR / EN row
    en_translations = []  # data of those rows
    for i in range(DETAIL_ROWS):
        if (entryDetailType[i].get().strip() == 'TR'
                and entryDetailLang[i].get().strip() == 'EN'):
            en_rows.append(i)
            en_translations.append(entryDetailData[i].get().strip())
    if len(en_rows) > 1:
        errorLabel.config(bg='#FFAAAA')
        errorLabel.config(text='**** more than one TR/EN translation '
                               '(lines ' + ', '.join(str(r + 1) for r in en_rows)
                               + '): nothing updated *****')
        print('error: ' + str(len(en_rows)) + ' TR/EN rows in the detail frame:')
        for r in en_rows:
            print('  line ' + str(r + 1) + ': ' + entryDetailData[r].get())
        print('Done!')
        return

    conn = None
    update_ok = False
    try:
        conn = db_connect()
        cur = conn.cursor()

        # first - delete the word from word1 and word2
        cur.execute('delete from word1 where wordkey = ?;', (upd_wordkey,))
        cur.execute('delete from word2 where wordkey = ?;', (upd_wordkey,))

        # second - insert the new data
        upd_hanzi = entryBaseWordHanzi.get()
        upd_pinyin = entryBaseWordPinyin.get()
        upd_meaning = entryBaseWordMeaning.get()
        # if there is exactly one english translation (TR / EN),
        # its data is used to populate the meaning field of word1
        if len(en_rows) == 1 and en_translations[0] != '':
            if upd_meaning.strip() != en_translations[0]:
                print('meaning field set from the TR/EN row: ' + en_translations[0])
            upd_meaning = en_translations[0]
        upd_frequency = entryBaseWordFrequency.get()
        upd_worked = entryBaseWordWorked.get()
        cur.execute('insert into word1(wordkey, simplified, pinyin, text, frequency, worked) values(?,?,?,?,?,?);',
                    (upd_wordkey, upd_hanzi, upd_pinyin, upd_meaning, upd_frequency, upd_worked))

        for i in range(DETAIL_ROWS):
            upd1_type = entryDetailType[i].get()
            upd1_lang = entryDetailLang[i].get()
            upd1_data = entryDetailData[i].get()
            if upd1_type in WORD2_TYPES and upd1_lang in WORD2_LANGS:
                cur.execute('insert into word2(wordkey, type, lang, data) values(?, ?, ?, ?);',
                            (upd_wordkey, upd1_type, upd1_lang, upd1_data))

        # everything succeeded - save the changes
        conn.commit()
        update_ok = True
        print('Done!')
    except Exception as e:
        # something failed - undo all the changes, the word stays as it was
        if conn is not None:
            conn.rollback()
        print("error in update_word")
        traceback.print_exc()
        errorLabel.config(bg='#FFAAAA')
        errorLabel.config(text=f'An error occurred while updating the word: {e}')
    finally:
        if conn is not None:
            conn.close()

    # after a successful update, read the word again from the database,
    # so the frame shows the word as it is now saved:
    # - by key  if the wordkey contains '@'
    # - by hanzi otherwise
    if update_ok:
        textWord.delete(0, tk.END)
        if "@" in upd_wordkey:
            print('update complete: reading the word again by key')
            textWord.insert(0, upd_wordkey)
            read_word('wordkey')
        else:
            print('update complete: reading the word again by hanzi')
            textWord.insert(0, upd_hanzi)
            read_word('simplified')


############################################################
# RIGHT PANEL: the meaning of the word from the APIs
############################################################

def mistral_only_text(content):
    """Extract the text of the answer, discarding the 'thinking' chunks of Mistral."""

    if isinstance(content, str):
        return content

    parts = []
    for chunk in content:
        if getattr(chunk, "type", None) == "text":
            parts.append(chunk.text)

    return "\n".join(parts)


def make_mistral_client():
    """
    Build the Mistral client with the API_TIMEOUT time limit.

    The name of the timeout parameter of the constructor changed in
    the history of the mistralai package:
    - recent versions (2.x, 3.x) use 'timeout_ms' (milliseconds)
    - older versions use 'timeout' (seconds)
    All the versions are tried in turn, so the program works with
    any installed version of the package.
    """

    key = read_api_key(MISTRAL_KEY_FILE)

    try:
        # recent versions of the package: timeout in milliseconds
        return Mistral(api_key=key, timeout_ms=API_TIMEOUT * 1000)
    except TypeError:
        pass

    try:
        # older versions of the package: timeout in seconds
        return Mistral(api_key=key, timeout=API_TIMEOUT)
    except TypeError:
        pass

    # very old versions: no timeout parameter accepted
    return Mistral(api_key=key)


def deepseek_answer(word):
    """
    Ask DeepSeek:
    1) the meanings of the word (pinyin + translations)
    2) if there is something interesting about the word
    """

    if not openai_sdk_ok:
        raise ImportError("The package 'openai' is not installed.\n"
                          'Install it with:  python -m pip install openai')

    client = OpenAI(api_key=read_api_key(DEEPSEEK_KEY_FILE),
                    base_url="https://api.deepseek.com",
                    timeout=API_TIMEOUT)

    # 1) meanings of the word
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": MEANINGS_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        stream=False
    )
    meanings = response.choices[0].message.content

    # 2) interesting things about the word
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": INTERESTING_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        stream=False
    )
    interesting = response.choices[0].message.content

    return (meanings + "\n\n" +
            "--------------------------------------------------\n" +
            "Interesting things about the word\n" +
            "--------------------------------------------------\n" +
            interesting)


def mistral_answer(word):
    """
    Ask Mistral:
    1) the meanings of the word (pinyin + translations)
    2) if there is something interesting about the word
    """

    if not mistral_sdk_ok:
        raise ImportError("The package 'mistralai' is not installed.\n"
                          'Install it with:  python -m pip install mistralai')

    client = make_mistral_client()

    # 1) meanings of the word
    response = client.chat.complete(
        model=MISTRAL_MODEL,
        messages=[
            {"role": "system", "content": MEANINGS_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        reasoning_effort="low"
    )
    meanings = mistral_only_text(response.choices[0].message.content)

    # 2) interesting things about the word
    response = client.chat.complete(
        model=MISTRAL_MODEL,
        messages=[
            {"role": "system", "content": INTERESTING_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        reasoning_effort="low"
    )
    interesting = mistral_only_text(response.choices[0].message.content)

    return (meanings + "\n\n" +
            "--------------------------------------------------\n" +
            "Interesting things about the word\n" +
            "--------------------------------------------------\n" +
            interesting)


def mistral5_answer(word):
    """
    Ask Mistral 5 Flash:
    1) the meanings of the word (pinyin + translations)
    2) if there is something interesting about the word

    Mistral 5 Flash uses the same key file and the same SDK as
    Mistral Large; the 'thinking' chunks are discarded in the
    same way, so the reasoning never shows in the answer.
    """

    if not mistral_sdk_ok:
        raise ImportError("The package 'mistralai' is not installed.\n"
                          'Install it with:  python -m pip install mistralai')

    client = make_mistral_client()

    # 1) meanings of the word
    response = client.chat.complete(
        model=MISTRAL5_MODEL,
        messages=[
            {"role": "system", "content": MEANINGS_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        reasoning_effort="low"
    )
    meanings = mistral_only_text(response.choices[0].message.content)

    # 2) interesting things about the word
    response = client.chat.complete(
        model=MISTRAL5_MODEL,
        messages=[
            {"role": "system", "content": INTERESTING_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        reasoning_effort="low"
    )
    interesting = mistral_only_text(response.choices[0].message.content)

    return (meanings + "\n\n" +
            "--------------------------------------------------\n" +
            "Interesting things about the word\n" +
            "--------------------------------------------------\n" +
            interesting)


def kimi_answer(word):
    """
    Ask Kimi (Moonshot):
    1) the meanings of the word (pinyin + translations)
    2) if there is something interesting about the word

    The Moonshot API is compatible with the OpenAI SDK: the same
    library used for DeepSeek is used, with the base_url of
    Moonshot and the key read from Kimi.txt.
    """

    if not openai_sdk_ok:
        raise ImportError("The package 'openai' is not installed.\n"
                          'Install it with:  python -m pip install openai')

    client = OpenAI(api_key=read_api_key(KIMI_KEY_FILE),
                    base_url=KIMI_BASE_URL,
                    timeout=API_TIMEOUT)

    # 1) meanings of the word
    response = client.chat.completions.create(
        model=KIMI_MODEL,
        messages=[
            {"role": "system", "content": MEANINGS_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        stream=False
    )
    meanings = response.choices[0].message.content

    # 2) interesting things about the word
    response = client.chat.completions.create(
        model=KIMI_MODEL,
        messages=[
            {"role": "system", "content": INTERESTING_REQUEST},
            {"role": "user", "content": "The word is " + word},
        ],
        stream=False
    )
    interesting = response.choices[0].message.content

    return (meanings + "\n\n" +
            "--------------------------------------------------\n" +
            "Interesting things about the word\n" +
            "--------------------------------------------------\n" +
            interesting)


############################################################
# threads
#
# The API calls are slow: they are executed in threads so that
# the GUI does not freeze. The threads never touch the tkinter
# widgets directly: they put the results in a queue, and the
# main thread reads the queue 10 times per second.
############################################################

result_queue = queue.Queue()

pending_jobs = 0
jobs_lock = threading.Lock()


def job_done():
    """Called at the end of every API job; when all jobs are finished, the button is enabled again."""
    global pending_jobs
    with jobs_lock:
        pending_jobs -= 1
        all_finished = (pending_jobs <= 0)
    if all_finished:
        result_queue.put(("done", None))


def start_api_job(window, worker, word, api_name):
    """Start one API call in a separate thread and show the answer (or the error) in 'window'."""

    def thread_body():
        try:
            result = worker(word)
        except Exception as e:
            result = "ERROR while asking " + api_name + ":\n\n" + str(e)
            print("ERROR while asking " + api_name + ":")
            traceback.print_exc()

        # console output
        print("The word is " + word + "   (" + api_name + ")")
        print(result)
        print()
        print()

        # the widgets of tkinter are updated only by the main thread
        result_queue.put(("answer", (window, result)))
        job_done()

    show_in_window(window, "Asking " + api_name + " ...")
    threading.Thread(target=thread_body, daemon=True).start()


def meanings_of_the_word():
    """Command of the button: ask the activated models about the word."""

    global pending_jobs

    word_raw = textWord1.get()
    if not word_raw.strip():
        messagebox.showwarning("No word", "Please insert a Chinese word in 'word 1'.")
        return

    # everything after '@' is ignored
    word = word_raw.split("@", 1)[0].strip()

    # the activated models: (answer window, worker, name of the model)
    jobs = []
    if deepseek_active.get():
        jobs.append((textDeepSeek, deepseek_answer, "DeepSeek"))
    if mistral_active.get():
        jobs.append((textMistral, mistral_answer, "Mistral Large"))
    if mistral5_active.get():
        jobs.append((textMistral5, mistral5_answer, "Mistral 5 Flash"))
    if kimi_active.get():
        jobs.append((textKimi, kimi_answer, "Kimi (Moonshot)"))

    if not jobs:
        messagebox.showwarning("No model activated",
                               "Please activate at least one model "
                               "with its 'active' checkbutton.")
        return

    button_words_read.configure(state="disabled")
    status_var.set("Waiting for the answers ...")

    pending_jobs = len(jobs)
    for window, worker, api_name in jobs:
        start_api_job(window, worker, word, api_name)


def jobs_finished():
    """All the API jobs are finished: enable the button again."""
    button_words_read.configure(state="normal")
    status_var.set("Done. Insert another word, or change the activated models.")


def poll_queue():
    """Executed by the main thread 10 times per second: reads the answers from the threads."""
    try:
        while True:
            kind, payload = result_queue.get_nowait()
            if kind == "answer":
                window, text = payload
                show_in_window(window, text)
            elif kind == "done":
                jobs_finished()
    except queue.Empty:
        pass
    root.after(100, poll_queue)


############################################################
# tkinter aspect
############################################################

root = tk.Tk()
root.title('Gestione del dizionario e delle parole')
root.geometry('3500x1600+30+30')

########################
# define tkinter style
########################

style = ttk.Style()
style.theme_use('clam')
style.configure("Yellow.TEntry", fieldbackground="yellow")
style.configure("Pink.TEntry", fieldbackground="pink")
style.configure('TButton', background='#f0f0ff', foreground='black',
                borderwidth=1, focusthickness=3, focuscolor='none')
style.map('TButton', foreground=[('disabled', 'gray50')],
          background=[('disabled', 'gray85')])
style.map('TButton', background=[('active', '#ffB0ff')])

########################
# main window: two panels
########################

root.columnconfigure(0, weight=0)
root.columnconfigure(1, weight=1)
root.rowconfigure(0, weight=1)

########################
# LEFT PANEL: word management
########################

frameManage = ttk.LabelFrame(master=root, text="Gestione del dizionario e delle parole")
frameManage.grid(column=0, row=0, sticky=tk.NS, padx=5, pady=5)

irow = 0

# place a label on the words window
messageManage = tk.Label(master=frameManage, text="Words!", fg='orange', font=('Arial', 28))
messageManage.grid(column=0, row=irow, sticky=tk.W, padx=5, pady=5)

# text to indicate the word to work on
irow = irow + 1
textWordLabel = tk.Label(master=frameManage, text="word:")
textWordLabel.grid(column=0, row=irow, sticky=tk.W, padx=5, pady=5)
textWord = ttk.Entry(master=frameManage, style="Yellow.TEntry")
textWord.grid(column=1, row=irow, sticky=tk.EW, padx=5, pady=5)
textWordError = tk.Label(master=frameManage, text="xxx")
textWordError.grid(column=2, row=irow, sticky=tk.W, padx=5, pady=5)
textWordNote = tk.Label(master=frameManage, text="xxx")
textWordNote.grid(column=3, row=irow, sticky=tk.W, padx=5, pady=5)
frameManage.columnconfigure(1, weight=1)

# control buttons - first row
irow = irow + 1
button_words_read_key = ttk.Button(master=frameManage, text='Read word (key)',
                                    command=lambda: read_word('wordkey'))
button_words_read_key.grid(column=0, row=irow, sticky=tk.W, padx=5, pady=5)

button_words_read_hanzi = ttk.Button(master=frameManage, text='Read word (hanzi)',
                                     command=lambda: read_word('simplified'))
button_words_read_hanzi.grid(column=1, row=irow, sticky=tk.W, padx=5, pady=5)

button_words_update = ttk.Button(master=frameManage, text='Update word', command=update_word)
button_words_update.grid(column=2, row=irow, sticky=tk.W, padx=5, pady=5)

# control buttons - second row
irow = irow + 1
button_words_skeleton = ttk.Button(master=frameManage, text='Add skeleton data', command=skeleton)
button_words_skeleton.grid(column=0, row=irow, sticky=tk.W, padx=5, pady=5)

button_words_skeletonUSE = ttk.Button(master=frameManage, text='Add skeleton data (USE)',
                                       command=skeletonUSE)
button_words_skeletonUSE.grid(column=1, row=irow, sticky=tk.W, padx=5, pady=5)

# word - basic information
irow = irow + 1
frameManage0 = ttk.Frame(master=frameManage, height=100, width=800, borderwidth=5, relief="ridge")
frameManage0.grid(column=0, row=irow, sticky=tk.NS, padx=5, pady=5, columnspan=10)

labelBaseWordKey = tk.Label(master=frameManage0, text="wordkey")
labelBaseWordKey.grid(column=0, row=0, sticky=tk.W, padx=5, pady=5)
labelBaseWordHanzi = tk.Label(master=frameManage0, text="汉字")
labelBaseWordHanzi.grid(column=1, row=0, sticky=tk.W, padx=5, pady=5)
labelBaseWordPinyin = tk.Label(master=frameManage0, text="pinyin")
labelBaseWordPinyin.grid(column=2, row=0, sticky=tk.W, padx=5, pady=5)
labelBaseWordMeaning = tk.Label(master=frameManage0, text="meaning")
labelBaseWordMeaning.grid(column=3, row=0, sticky=tk.W, padx=5, pady=5)
labelBaseWordFrequency = tk.Label(master=frameManage0, text="frequency")
labelBaseWordFrequency.grid(column=4, row=0, sticky=tk.W, padx=5, pady=5)
labelBaseWordWorked = tk.Label(master=frameManage0, text="worked")
labelBaseWordWorked.grid(column=5, row=0, sticky=tk.W, padx=5, pady=5)

entryBaseWordKey = ttk.Entry(master=frameManage0)
entryBaseWordKey.grid(column=0, row=2, sticky=tk.EW, padx=5, pady=5)
entryBaseWordHanzi = ttk.Entry(master=frameManage0)
entryBaseWordHanzi.grid(column=1, row=2, sticky=tk.EW, padx=5, pady=5)
entryBaseWordPinyin = ttk.Entry(master=frameManage0)
entryBaseWordPinyin.grid(column=2, row=2, sticky=tk.EW, padx=5, pady=5)
entryBaseWordMeaning = ttk.Entry(master=frameManage0)
entryBaseWordMeaning.grid(column=3, row=2, sticky=tk.EW, padx=5, pady=5)
entryBaseWordFrequency = ttk.Entry(master=frameManage0)
entryBaseWordFrequency.grid(column=4, row=2, sticky=tk.EW, padx=5, pady=5)
entryBaseWordWorked = ttk.Entry(master=frameManage0)
entryBaseWordWorked.grid(column=5, row=2, sticky=tk.EW, padx=5, pady=5)

for col in range(6):
    frameManage0.columnconfigure(col, weight=1)

# secondary word frame (35 detail rows)
irow = irow + 1
frameManage1 = ttk.Frame(master=frameManage, height=1000, width=800, borderwidth=5, relief="ridge")
frameManage1.grid(column=0, row=irow, sticky=tk.NS, padx=5, pady=5, columnspan=10)

labelDetailType = tk.Label(master=frameManage1, text="type", width=5)
labelDetailType.grid(column=0, row=0, sticky=tk.EW, padx=5, pady=5)
labelDetailLang = tk.Label(master=frameManage1, text="language", width=5)
labelDetailLang.grid(column=1, row=0, sticky=tk.EW, padx=5, pady=5)
labelDetailData = tk.Label(master=frameManage1, text="data", width=80)
labelDetailData.grid(column=2, row=0, sticky=tk.EW, padx=5, pady=5)
labelDetailEdit = tk.Label(master=frameManage1, text="edit", width=2)
labelDetailEdit.grid(column=3, row=0, sticky=tk.EW, padx=5, pady=5)

entryDetailType = [ttk.Entry(master=frameManage1) for i in range(DETAIL_ROWS)]
entryDetailLang = [ttk.Entry(master=frameManage1) for i in range(DETAIL_ROWS)]
entryDetailData = [ttk.Entry(master=frameManage1) for i in range(DETAIL_ROWS)]
entryDetailEdit = [ttk.Button(master=frameManage1) for i in range(DETAIL_ROWS)]
for i in range(0, DETAIL_ROWS):
    entryDetailType[i].grid(row=(i + 1), column=0, sticky='we')
    entryDetailLang[i].grid(row=(i + 1), column=1, sticky='we')
    entryDetailData[i].grid(row=(i + 1), column=2, sticky='we')
    entryDetailEdit[i].config(command=lambda idx=i: edit_word(idx))
    entryDetailEdit[i].grid(row=(i + 1), column=3, sticky='we')

frameManage1.columnconfigure(0, weight=3)
frameManage1.columnconfigure(1, weight=3)
frameManage1.columnconfigure(2, weight=40)
frameManage1.columnconfigure(3, weight=1)

# label for the errors
irow = irow + 1
errorLabel = tk.Label(master=frameManage, width=100, text="")
errorLabel.grid(column=0, row=irow, columnspan=10, sticky=tk.W, padx=5, pady=5)


########################
# RIGHT PANEL: word meanings from the APIs
########################

frameGenerate = ttk.LabelFrame(master=root, text="Words from API!")
frameGenerate.grid(column=1, row=0, sticky=tk.NSEW, padx=5, pady=5)
frameGenerate.columnconfigure(0, weight=1)
frameGenerate.rowconfigure(2, weight=1)

# place a label on the words window
messageGenerate = tk.Label(master=frameGenerate, text="Words from API!", fg='orange',
                           font=('Arial', 28))
messageGenerate.grid(column=0, row=0, sticky=tk.W, padx=5, pady=5)

# top frame: word and button
frameGenTop = ttk.Frame(master=frameGenerate)
frameGenTop.grid(column=0, row=1, sticky=tk.EW, padx=5, pady=5)
frameGenTop.columnconfigure(1, weight=1)

# text to indicate the word to work on
textWordLabel1 = tk.Label(master=frameGenTop, text="word 1:")
textWordLabel1.grid(column=0, row=0, sticky=tk.W, padx=5, pady=5)

textWord1 = ttk.Entry(master=frameGenTop, style="Yellow.TEntry")
textWord1.grid(column=1, row=0, sticky=tk.EW, padx=5, pady=5)

# control button for the word
button_words_read = ttk.Button(master=frameGenTop, text='Meanings of the word',
                               command=meanings_of_the_word)
button_words_read.grid(column=1, row=1, sticky=tk.W, padx=5, pady=5)

# pressing Enter in the entry field is like pressing the button
textWord1.bind("<Return>", lambda event: meanings_of_the_word())

# status line
status_var = tk.StringVar(value="Insert a Chinese word and press the button.")
status_label = tk.Label(master=frameGenTop, textvariable=status_var, fg='blue')
status_label.grid(column=0, columnspan=2, row=2, sticky=tk.W, padx=5, pady=5)

# frame with the answer windows
frameAnswers = ttk.Frame(master=frameGenerate)
frameAnswers.grid(column=0, row=2, sticky=tk.NSEW, padx=5, pady=5)
frameAnswers.columnconfigure(0, weight=1)
frameAnswers.columnconfigure(1, weight=1)
frameAnswers.columnconfigure(2, weight=1)
frameAnswers.columnconfigure(3, weight=1)
frameAnswers.rowconfigure(0, weight=1)

frameDeepSeek = ttk.LabelFrame(master=frameAnswers, text="DeepSeek")
frameDeepSeek.grid(column=0, row=0, sticky=tk.NSEW, padx=5, pady=5)

frameMistral = ttk.LabelFrame(master=frameAnswers, text="Mistral Large")
frameMistral.grid(column=1, row=0, sticky=tk.NSEW, padx=5, pady=5)

frameMistral5 = ttk.LabelFrame(master=frameAnswers, text="Mistral 5 Flash")
frameMistral5.grid(column=2, row=0, sticky=tk.NSEW, padx=5, pady=5)

frameKimi = ttk.LabelFrame(master=frameAnswers, text="Kimi (Moonshot)")
frameKimi.grid(column=3, row=0, sticky=tk.NSEW, padx=5, pady=5)

# active flag of every model: the 'active' checkbutton of every
# model decides, time by time, which models are asked
deepseek_active = tk.BooleanVar(value=True)
mistral_active = tk.BooleanVar(value=True)
mistral5_active = tk.BooleanVar(value=True)
kimi_active = tk.BooleanVar(value=True)


def make_answer_window(master):
    """Create a read-only text window with a scrollbar."""
    frame = ttk.Frame(master=master)
    frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)

    text = tk.Text(master=frame, wrap="word", state="disabled")
    text.grid(column=0, row=0, sticky=tk.NSEW)

    scrollbar = ttk.Scrollbar(master=frame, command=text.yview)
    scrollbar.grid(column=1, row=0, sticky=tk.NS)
    text.configure(yscrollcommand=scrollbar.set)

    return text


def show_in_window(text_widget, answer):
    """Show 'answer' in a text window of the GUI."""
    text_widget.configure(state="normal")
    text_widget.delete("1.0", tk.END)
    text_widget.insert(tk.END, answer)
    text_widget.see(tk.END)
    text_widget.configure(state="disabled")


def checkbutton_toggled(active_var, text_widget):
    """Called when one of the 'active' checkbuttons is clicked:
    a model deactivated by the user immediately shows it in its window,
    so an old answer is never mistaken for a new one."""
    if not active_var.get():
        show_in_window(text_widget, "(model not activated)")


# checkbutton to activate/deactivate every model
check_deepseek = ttk.Checkbutton(master=frameDeepSeek, text='active', variable=deepseek_active,
                                 command=lambda: checkbutton_toggled(deepseek_active, textDeepSeek))
check_deepseek.pack(fill=tk.X, padx=5, pady=(5, 2))
textDeepSeek = make_answer_window(frameDeepSeek)

check_mistral = ttk.Checkbutton(master=frameMistral, text='active', variable=mistral_active,
                                command=lambda: checkbutton_toggled(mistral_active, textMistral))
check_mistral.pack(fill=tk.X, padx=5, pady=(5, 2))
textMistral = make_answer_window(frameMistral)

check_mistral5 = ttk.Checkbutton(master=frameMistral5, text='active', variable=mistral5_active,
                                 command=lambda: checkbutton_toggled(mistral5_active, textMistral5))
check_mistral5.pack(fill=tk.X, padx=5, pady=(5, 2))
textMistral5 = make_answer_window(frameMistral5)

check_kimi = ttk.Checkbutton(master=frameKimi, text='active', variable=kimi_active,
                             command=lambda: checkbutton_toggled(kimi_active, textKimi))
check_kimi.pack(fill=tk.X, padx=5, pady=(5, 2))
textKimi = make_answer_window(frameKimi)


########################
# keep the window displaying
########################

root.after(100, poll_queue)
root.mainloop()
