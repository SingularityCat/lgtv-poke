LGTV Poke
=========

A simple Python library and systemd service for turning on/off a LG TV via its serial port.

Installation
------------

A bit rough and ready, but...

0. Ensure your user can open the serial port - see ``61-lgtv-tty.rules`` for an example.
1. ``install -D ./lgtv.py ~/.local/lib/$(python3 -c 'import sys; print(f"python{sys.version_info.major}.{sys.version_info.minor}")')/site-packages/lgtv.py``
2. ``install -D -m 0755 ./lgtv-poke ~/.local/lib/lgtv-poke``
3. ``install -D ./lgtv-poke.service ~/.config/systemd/user/lgtv-poke.service``
4. Edit ``~/.config/systemd/user/lgtv-poke.service`` as appropriate (i.e. change input, maybe tty)
5. ``systemctl --user enable lgtv-poke.service``
