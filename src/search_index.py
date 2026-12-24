"""Build the site's title indexes from the same snapshot used for browsing."""

import json
from pathlib import Path


def build_indexes(database: Path, output: Path) -> None:
    """Include only published pages, even if a category has shrunk since the last update."""
    output.mkdir(parents=True, exist_ok=True)
    for metadata in database.glob('*/pages.json'):
        category = metadata.parent
        pages = json.loads(metadata.read_text(encoding='utf-8'))
        titles = []
        for number in range(1, pages['pages'] + 1):
            page = category / f'all_page_{number}.json'
            items = json.loads(page.read_text(encoding='utf-8'))
            titles.extend({'id': item['id'], 'title': item['title']} for item in items)

        index = output / f'{category.name}.json'
        index.write_text(json.dumps(titles, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


if __name__ == '__main__':
    build_indexes(Path('database'), Path('gh-pages-template/assets/search'))
