LGTV Poke
=========

A simple Python library and systemd service for controlling or turning on/off a LG TV via its serial port.

Installation
------------

A bit rough and ready, but...

0. Create a udev rule to symlink your serial port to ``/dev/serial/lgtv`` and create a ``serial-lgtv.device`` entry.
    See ``61-lgtv-tty.rules`` for an example of how to do this.
1. ``install -D -m 0755 ./lgtv.py /usr/local/lib/lgtv-poke``
2. ``install -m 0644 ./lgtv-poke@.service /etc/systemd/system/``
3. ``systemctl enable lgtv-poke@HDMI2.service`` (change "HDMI2" to whatever your desired input is)
