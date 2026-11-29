"""使用与工作台相同的场景入口。"""
from argparse import ArgumentParser
from json import dumps
from sys import stdout

from .allocation_desk.dataloader import basket_choices
from .allocation_desk.service import ledger_view
from .presentation import export_run
from .scenarios import UnknownScenario, choices
from .workflow import replay


def main(argv=None):
    parser = ArgumentParser(description='生鲜缺货替代推荐')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('scenarios', help='列出随工程附带的回放场景')
    commands.add_parser('baskets', help='列出整篮分配回放场景')
    execute = commands.add_parser('replay', help='执行单行场景并生成业务结果')
    execute.add_argument('scenario')
    execute.add_argument('--format', choices=('json', 'csv'), default='json')
    basket = commands.add_parser('basket', help='执行整篮多缺货行分配回放')
    basket.add_argument('basket_id')
    args = parser.parse_args(argv)
    if args.action == 'scenarios':
        print(dumps(choices(), ensure_ascii=False, indent=2))
        return 0
    if args.action == 'baskets':
        print(dumps(basket_choices(), ensure_ascii=False, indent=2))
        return 0
    if args.action == 'basket':
        try:
            print(dumps(ledger_view(args.basket_id), ensure_ascii=False,
                        indent=2, allow_nan=False))
        except LookupError:
            parser.error('找不到整篮场景 ' + args.basket_id)
        return 0
    try:
        result = replay(args.scenario)
    except UnknownScenario:
        parser.error('找不到场景 ' + args.scenario)
    if args.format == 'csv':
        stdout.write(export_run(result))
    else:
        print(dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
