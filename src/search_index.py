"""Build the site's title indexes from the same snapshot used for browsing."""

import json
from pathlib import Path


def build_indexes(database: Path, output: Path) -> None:
    """Include only published pages, even if a category has shrunk since the last update."""
    output.mkdir(parents=True, exist_ok=True)
    for metadata in database.glob('*/pages.json'):
        category = metadata.parent
        page_count = json.loads(metadata.read_text(encoding='utf-8'))['pages']
        if type(page_count) is not int or page_count < 0:
            raise ValueError(f'Invalid page count in {metadata}')

        # Bound iteration by the files on disk. Older snapshots can leave extra pages behind.
        available = sorted(category.glob('all_page_*.json'), key=lambda path: int(path.stem.removeprefix('all_page_')))
        titles = []
        for number, page in enumerate(available[:page_count], start=1):
            expected = category / f'all_page_{number}.json'
            if page != expected:
                raise FileNotFoundError(expected)
            items = json.loads(page.read_text(encoding='utf-8'))
            titles.extend({'id': item['id'], 'title': item['title']} for item in items)

        if len(available) < page_count:
            raise FileNotFoundError(category / f'all_page_{len(available) + 1}.json')

        index = output / f'{category.name}.json'
        index.write_text(json.dumps(titles, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


if __name__ == '__main__':
    build_indexes(Path('database'), Path('gh-pages-template/assets/search'))
