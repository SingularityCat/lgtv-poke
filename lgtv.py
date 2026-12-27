#!/usr/bin/env python3

# Copyright 2025, Elliot Thomas
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

import enum
import logging
import os
import termios
import time

from types import TracebackType
from typing import Self


log = logging.getLogger(__name__)


class LGTVError(Exception):
    pass


class LGTVConnectionError(LGTVError):
    pass


class LGTVTimeoutError(LGTVError):
    pass


class LGTVProtocolError(LGTVError):
    pass


class LGTVCommandError(LGTVError):
    pass


class LGTVScreenMuteMode(enum.Enum):
    OFF = b"00"
    SCREEN = b"01"
    VIDEO = b"10"


class LGTVInputSource(enum.Enum):
    DTV = b"00"
    ATV = b"10"
    AV1 = b"20"
    AV2 = b"21"
    COMPONENT1 = b"40"
    COMPONENT2 = b"41"
    RGB = b"60"
    HDMI1 = b"90"
    HDMI2 = b"91"
    HDMI3 = b"92"
    HDMI4 = b"93"


class LGTV:
    ttydev: str
    ttyfd: int | None
    setid: int
    original_tattrs: list[int | list[int]] | None

    def __init__(self, ttydev: str, setid: int = 0):
        if setid < 0 or setid > 99:
            raise ValueError("Invalid setid %d, must be between 0 and 99" % setid)

        self.ttydev = ttydev
        self.ttyfd = None
        self.setid = setid
        self.original_tattrs = None

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(
            self,
            exc_type: type[BaseException] | None,
            exc: BaseException | None,
            traceback: TracebackType | None
        ):
        self.close()

    def connect(self):
        if self.ttyfd is not None:
            return

        try:
            fd = os.open(
                self.ttydev,
                os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK
            )
        except OSError as err:
            raise LGTVConnectionError("Cannot open TTY") from err

        try:
            self.original_tattrs = termios.tcgetattr(fd)
            tattrs = [
                0,  # iflag
                0,  # oflag
                termios.CREAD | termios.CLOCAL | termios.CS8,  # cflag
                0,  # lflag
                termios.B9600,
                termios.B9600,
                [termios._POSIX_VDISABLE] * termios.NCCS
            ]
            tattrs[6][termios.VMIN] = 0
            tattrs[6][termios.VTIME] = 5  # 0.5 second

            termios.tcsetattr(fd, termios.TCSAFLUSH, tattrs)

            # drain any buffered data from the tty now - but don't wait.
            try:
                while len(junk := os.read(fd, 4096)) > 0:
                    pass
            except BlockingIOError:
                pass

            os.set_blocking(fd, True)

        except OSError as err:
            os.close(fd)
            raise LGTVConnectionError("Cannot set serial attributes") from err

        self.ttyfd = fd

    def close(self):
        if self.ttyfd is not None:
            try:
                termios.tcsetattr(self.ttyfd, termios.TCSAFLUSH, self.original_tattrs)
                self.original_tattrs = None
            except OSError:
                pass
            os.close(self.ttyfd)
            self.ttyfd = None

    def reset(self):
        # Write a delibirately invalid command with line termination,
        #  then remove and discard any random rubbish that might be floating around.
        os.write(self.ttyfd, b".\r\n")
        termios.tcdrain(self.ttyfd)

        while len(junk := os.read(self.ttyfd, 4096)) > 0:
            log.debug("junk: %r", junk)

    def communicate(self, cmd: bytes, data: bytes) -> tuple[bytes, bytes]:
        # Protocol is done in ASCII.
        #
        # Request format:
        #    <request> ::= <cmd byte 1> <cmd byte 2> " " <setid> " " <data> "\r"
        #
        # Response format:
        #    <status> ::= "OK" | "NG"
        #    <response> ::= <cmd byte 2> " " <setid> " " <status> <data> "x"
        #
        # <setid> is in hex - TV seems to accept one or two byte values here,
        #  but always responds with 2 byte values.
        # This means requests are either 8 or 9 bytes, but responses are always 10 bytes.
        #
        # Command byte one is one of 'kxjm'
        # Command byte two is one of 'abcdefghijklmpqrstuv'

        # If we encounter an error (timeout, or response that doesn't make sense),
        #  we will 'reset' the connection before raising an error.

        req = b"%b %02x %b\r\n" % (cmd, self.setid, data)
        log.debug("sent: %r", req)
        os.write(self.ttyfd, req)

        rsp = b""
        while len(rsp) < 10:
            part = os.read(self.ttyfd, 10 - len(rsp))
            if len(part) == 0:
                self.reset()
                raise LGTVTimeoutError(
                    "Timed out while reading response, got: %r" % rsp
                )
            rsp += part
        log.debug("recv: %r", rsp)

        if not rsp.endswith(b"x") or rsp[0] != cmd[1] or rsp.count(b" ") < 2:
            self.reset()
            raise LGTVProtocolError(
                "Unexpected response, got: %r" % rsp
            )

        _, _, ret = rsp.split(b" ", 2)

        status = ret[0:2]
        data = ret[2:4]

        if status != b"OK" and status != b"NG":
            self.reset()
            raise LGTVProtocolError(
                "Unknown status %r, got: %r" % (status, rsp)
            )

        return status, data

    def issue_command(self, cmd: bytes, data: bytes) -> bytes:
        status, retdata = self.communicate(cmd, data)
        if status != b"OK":
            raise LGTVCommandError(
                "Command failed: %r / %r -> %r / %r" % (cmd, data, status, retdata)
            )
        return retdata

    def get_power_state(self) -> bool:
        cur = self.issue_command(b"ka", b"FF")
        return True if cur == b"01" else False

    def set_power_state(self, state: bool):
        self.issue_command(b"ka", b"01" if state else b"00")
        # When the TV starts up, the firmware/bootloader spews some logs
        #  on the serial port at baud rate 115200. We might catch some of
        #  this as rubbish that will ruin the next command.
        # Additionally, when the TV shuts down, the embedded Linux on it does
        #  an emergency sync - this is logged to the serial port.
        #
        # Furthermore bootup isn't instant - power status/queries are handled by
        #  some kind of microcontroller that intercepts commands until the TV has
        #  booted. In this state, the power state will indicate the TV is on, but
        #  all other commands will fail.

        # To deal with all this, we need to do something different for
        #  transitioning to a powered on state and a powered off state.
        #
        # For off -> on, we'll just try to read something non-power until
        #  we get a coherent response (but give up after a few attempts).
        #
        # For on -> off, we'll query the power state after a short delay.
        # If we try and read the state too quickly, we might get
        #  a valid response before the shutdown crap leaks into the terminal.
        if not state:
            time.sleep(3)

        attempts = 15
        while attempts > 0:
            try:
                if state:
                    self.get_screen_mute()
                else:
                    self.get_power_state()
                break
            except (LGTVCommandError, LGTVProtocolError, LGTVTimeoutError):
                pass
            attempts -= 1
        else:
            raise LGTVProtocolError("Failed to read back power state successfully.")

    def get_volume(self) -> int:
        cur = self.issue_command(b"kf", b"FF")
        return int(cur, 16)

    def set_volume(self, vol: int):
        if vol < 0 or vol > 100:
            raise ValueError(
                "Volume %d is out of range (must be between 0 and 100)" % vol
            )
        self.issue_command(b"kf", b"%02X" % vol)

    def get_volume_mute(self) -> bool:
        cur = self.issue_command(b"ke", b"FF")
        return True if cur == b"00" else False

    def set_volume_mute(self, mute: bool):
        self.issue_command(b"ke", b"00" if mute else b"01")

    def get_screen_mute(self) -> LGTVScreenMuteMode:
        cur = self.issue_command(b"kd", b"FF")
        return LGTVScreenMuteMode(cur)

    def set_screen_mute(self, mode: LGTVScreenMuteMode):
        self.issue_command(b"kd", mode.value)

    def get_input_source(self) -> LGTVInputSource:
        cur = self.issue_command(b"xb", b"FF")
        return LGTVInputSource(cur)

    def set_input_source(self, src: LGTVInputSource):
        self.issue_command(b"xb", src.value)

    def send_remote_control_code(self, code: int):
        if code < 0 or code > 0xFF:
            raise ValueError(
                "Remote control code %d is out of range (must be between 0 and 256)" % code
            )
        self.issue_command(b"mc", b"%02X" % code)


if __name__ == "__main__":
    import argparse
    import sys

    def cmd_repl(args: argparse.Namespace):
        import code
        import readline
        import rlcompleter

        with LGTV(args.tty, args.setid) as lgtv:
            globals()["lgtv"] = lgtv
            readline.parse_and_bind("tab: complete")
            code.interact(local=globals())

    def cmd_sys_on(args: argparse.Namespace):
        with LGTV(args.tty, args.setid) as tv:
            if not tv.get_power_state():
                print(f"Powering on TV and switching input to {args.input.name}")
                tv.set_power_state(True)
                tv.set_input_source(args.input)
            else:
                print("TV already on, not switching input")

    def cmd_sys_off(args: argparse.Namespace):
        with LGTV(args.tty, args.setid) as tv:
            if tv.get_power_state():
                try:
                    current_input = tv.get_input_source()
                except LGTVCommandError:
                    current_input = None
                if current_input == args.input:
                    print("Powering off TV")
                    tv.set_power_state(False)
                else:
                    print("Not powering off TV as current input source differs.")

    ap = argparse.ArgumentParser()
    ap.add_argument("-t", "--tty", default="/dev/serial/lgtv")
    ap.add_argument("-s", "--setid", default=0, type=int)
    ap.add_argument("-v", "--verbose", action="store_true", default=False)
    spo = ap.add_subparsers(required=True)

    sp = spo.add_parser("repl")
    sp.set_defaults(func=cmd_repl)

    for name, func in [("sys-on", cmd_sys_on), ("sys-off", cmd_sys_off)]:
        sp = spo.add_parser(name)
        sp.add_argument("input", choices=LGTVInputSource, type=lambda i: LGTVInputSource[i])
        sp.set_defaults(func=func)

    args = ap.parse_args()

    if args.verbose or args.func is cmd_repl:
        logging.basicConfig(
            level="DEBUG",
            format="%(asctime)s - %(levelname)8s - [%(funcName)s] %(message)s",
            stream=sys.stderr
        )

    sys.exit(args.func(args))
