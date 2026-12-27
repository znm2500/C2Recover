"""ConstructRecover for Windows. Double-click for GUI or pass one or more exports."""
from __future__ import annotations
import argparse
import sys
from recover_cli import cli, parser


def gui(args, smoke=False):
    from desktop import gui as launch
    return launch(args, smoke)


def main():
    if sys.stdout and hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    cmd=parser()
    cmd.add_argument('--smoke-gui',action='store_true',help=argparse.SUPPRESS)
    args=cmd.parse_args()
    if args.smoke_gui:return gui(args,True)
    if args.quiet or (args.inputs and not getattr(sys,'frozen',False)):return cli(args)
    return gui(args)


if __name__=='__main__':
    raise SystemExit(main())
