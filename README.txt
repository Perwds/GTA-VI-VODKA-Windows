GTA VI on PC with VODKA - Windows
=================================

What this is: the GTA VI Launcher (mods, foliage, PC tuning, game options)
and VODKA, which runs the Xbox build 1.0.2.1 of GTA VI on Windows. The game
itself is NOT included: you need your own copy of the game files.

Needs
  - Windows 10 or 11, 64-bit, a DirectX 12 graphics card (NVIDIA RTX, AMD RX
    6000 or newer, or Intel Arc recommended) and an up-to-date graphics driver.
  - Python 3 from https://www.python.org/downloads/ (tick "Add python.exe to
    PATH" while installing), or run:  winget install Python.Python.3.13
  - Internet on the first start (see below).

Start
  1. Unzip this whole folder somewhere with space, e.g. C:\Games\GTA-VI-VODKA.
     Keep "launcher" and "vodka" side by side.
     (If you got it as two zips, unzip BOTH into the same place: part 2 adds
     vodka\bin\shader-replace, the shader fixes.)
  2. Double-click "Start GTA VI.cmd".
  3. Press PLAY and pick your game folder (the one with
     game_scarlett_master.exe). The launcher remembers it.

First start
  - The launcher checks your PC (graphics card, video memory, CPU, RAM) and
    picks the fastest settings for it: DLSS or FSR and its quality, textures,
    draw distance, crowds and foliage. "Optimize for my PC" does it again.
  - It downloads, once, the files that are not ours to share, straight from
    their makers and checked by SHA-256: Microsoft's DirectX 12 Agility SDK,
    NVIDIA DLSS (RTX cards) or AMD FSR (other cards).
  - The game then builds its shaders: 5 to 15 minutes the first time only.

In the launcher
  - AMD Radeon card? Pick "VIctory Bogdy (AMD)" at the top: a version of
    VODKA made for AMD cards (GPL-3.0, by victory-bogdy; source on Radicle,
    rad:zAcnoYcDAjaT2pVwiEwrtdHZ2DRk). The first PLAY downloads it (about
    160 MB, checked by SHA-256) into engines\victory-bogdy.
  - Aim for Quality / Balanced / Performance / Max FPS, then Optimize for my
    PC: it sets upscaling, frame generation, shadows, lighting, water,
    effects, draw distance and more for your graphics card.
  - All settings: every graphics and game setting (over 100), grouped and
    searchable, the same as the in-game F10 menu.
  - Game options: resolution, Series S/X profile, skip intro, V-Sync,
    language, DLSS preset, PlayStation controller and more.
  - Foliage: Full / Less / Low, for more frames.
  - Clothes & hotkeys (needs Menyoo DX12): copy the nearest person's
    outfit with Ctrl+O, a random outfit with Ctrl+Shift+O, back to your own
    character with Ctrl+Shift+P, and more keys you pick; share saved outfits
    with friends. Ctrl+F7 in the game reloads the keys.
  - More > Skip the prologue: starts the game from a save just past the
    prologue (the mission "Gone Fishing"); in the game pick Continue. Your own
    save is backed up first (More > Go back to a save backup). More > Share my
    save / Load a save trade saves with friends.
  - Play together > Story co-op (Menyoo): play the story together, with
    missions, objectives, companions and cutscenes synced, no VPN needed.
    Needs Menyoo DX12 with Online (Get mods > menyoo-dx12, Online zip ticked).
    In the game press F7 > Online: the host picks Host Session and sends the
    6-letter invite code, the friend picks Join by Code. Same Menyoo version.
  - Play together > Shared world (ReVIved-MP): one of you picks Host, the other Join a friend and types
    the host's address. Uses ReVIved-MP (github.com/ReVIvedMP/ReVIved-MP,
    GPL-3.0), downloaded the first time. You share one world; each loads
    their own story save past the prologue. To reach each other, be on the
    same home network or join the same VPN (Tailscale, ZeroTier, Radmin or
    Hamachi). Windows may ask to let revived-server.exe through the
    firewall: allow it.
    Story: missions themselves aren't shared, but with "Follow the host's
    story" (on by default) the joining player's PLAY loads the host's latest
    save first (their own is backed up), so you're both at the same mission:
    one plays it, the other rides along (F8 > Players, F6 takes a seat in
    their car). The host's launcher shares it on TCP port 7778.
  - Mods: Get mods, tick the ones you want, PLAY copies them in.
    Remove takes the selected mod out.
  - Updates (button under the mod list, or More): VODKA and your mods,
    with each one's update log. They update by themselves when the
    launcher opens (at most every 6 hours; untick "Install updates
    automatically" to be asked instead). Mod settings are kept; the
    VODKA you had is kept too ("Go back to VODKA ...").
  - More > "Start the game when the launcher opens".

Updates
  - The launcher checks GitHub for a new version each time it opens (the
    version is shown next to the title) and asks before updating. Updates keep
    your mods, saves, settings and downloaded files. More > Check for updates.

In the game
  - F10: settings menu (arrows change values, Tab changes page).
  - F9: performance panel (turn on in Game options).

Files
  vodka\data   your saves and settings     vodka\cache   shader cache
  vodka\logs   play.log, for when something goes wrong
  launcher\launcher.json   the launcher's own choices

Banner art: "Skyline background" by FabinhoSC (CC0), see
launcher\assets\CREDITS.txt.

Legal: VODKA and larp are free software (GPL-3.0); see vodka\VODKA-BUILD.txt
and vodka\LICENSE-VODKA.txt. Unofficial; not affiliated with Rockstar Games,
Take-Two, Microsoft or Xbox. Use only with a copy of the game you own.
