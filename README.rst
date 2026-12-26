LGTV Poke
=========

A simple Python library and systemd service for controlling or turning on/off a LG TV via its serial port.

Installation
------------

A bit rough and ready, but...

0. Ensure your user can open the serial port - see ``61-lgtv-tty.rules`` for an example.
1. ``install -D -m 0755 ./lgtv.py ~/.local/lib/lgtv-poke``
2. ``install -D ./lgtv-poke.service ~/.config/systemd/user/lgtv-poke.service``
3. Edit ``~/.config/systemd/user/lgtv-poke.service`` as appropriate (i.e. change input, maybe tty)
4. ``systemctl --user enable lgtv-poke.service``
