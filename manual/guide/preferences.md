# Preferences

**Preferences**, in the bar at the top of the window, holds the settings of this computer rather than of an analysis.
They are not saved in settings files, and they stay as they are when you open a settings file or go back to the
defaults. A run still records them in its `settings_used.json`, so that you can see later what it used.

<figure markdown>
![The Preferences page](../images/gui_preferences.png){ .shot }
</figure>

## Cellpose on this computer

**Use the graphics card (GPU) for Cellpose**: Cellpose is much faster on a graphics card. Switch it off only when the
graphics card has too little memory, or to leave it free for other work.

Below it, one row each for **Cellpose 3** (models *cyto3*, *nuclei*, *cyto2_cp3*) and **Cellpose 4** (*cpsam*,
Cellpose-SAM) says which installation is used, with its version and whether it finds the graphics card:

- **installed with FAST-HIPPOS**: the copy the setup installed (or *Install with FAST-HIPPOS* did);
- **your installation**: a Python environment with Cellpose that you chose;
- **found: your choice**: FAST-HIPPOS found an installation on this computer, but does not use it until you press
  *Use this installation*. Nothing in it is changed.

*Change* shows the choices again: an installation that was found, *Install with FAST-HIPPOS* (about 4.5 GB with a
graphics card, 1.1 GB without; it can take 5 to 20 minutes, and you can keep working meanwhile), or *Choose my own
python.exe…*. *Search again* looks in the usual places (conda, mamba, uv and venv folders); *Search all drives* looks
through all local drives, which can take several minutes. See also [Installation → Cellpose](../start/install.md#cellpose).

## The window

**Open FAST-HIPPOS in a window of its own**: on, FAST-HIPPOS starts in a window without tabs or address bar, like a
normal program (with Edge or Chrome; otherwise in a tab). Off: in a tab of your web browser. It takes effect at the
next start.

**Tell me when an analysis is done**: a notice of the system and a short tone when an analysis ends while the window is
not in front. The browser has to allow the notices once; if you blocked them there, allow them again in the site
permissions of the browser.

Below it: the version of FAST-HIPPOS, where it is installed, its Python, and the folder where the window keeps its
settings and the list of recent experiments (`.fast_hippos` in your user folder).

## Updates

**Check for updates once a day**: FAST-HIPPOS asks GitHub once a day whether there is a newer version; nothing else
is sent. A newer version is offered in a bar at the top of the window. **Check for updates now** asks at once, and
shows what is new and *Install update*. See [Installation → Updates](../start/install.md#updates).

## Problem report

When something does not work, a problem report collects in one text file what is needed to find out why:

- the version of FAST-HIPPOS and of Python, and where they are;
- the computer: system, processor, memory, graphics card and its driver;
- the Cellpose environments, with the versions of Cellpose and PyTorch and the graphics card they found;
- the settings, without the names of images, folders and readouts, and how many images of which file type;
- the end of the window's log and of the experiment's log.

Your user name is left out of the paths. The experiment's log can hold the names of images: read the report before
you send it. **Save report…** saves it as a text file, **Copy** puts it on the clipboard, and **Report on GitHub**
opens a new issue (with a GitHub account), to which you attach the saved report. Nothing is sent by itself. You can
also give the report to an AI assistant, with what you did and what went wrong.
