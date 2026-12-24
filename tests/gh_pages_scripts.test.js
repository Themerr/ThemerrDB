/**
 * @jest-environment jsdom
 * @jest-environment-options {"url": "https://themerr.lizardbyte.dev/"}
 *
 * @file Tests for the static GitHub Pages JavaScript.
 */
/* global document */

const {
  afterEach,
  beforeEach,
  describe,
  expect,
  jest,
  test
} = require('@jest/globals')

const ITEM_LOADER_PATH = '../gh-pages-template/assets/js/item_loader.js'
const YOUTUBE_PLAYER_PATH = '../gh-pages-template/assets/js/yt.js'
const TEST_URL_BASE = 'https://preview.example'

/**
 * Build the page nodes expected by item_loader.js.
 *
 * @returns {void}
 */
function buildItemLoaderDocument() {
  document.body.innerHTML = `
    <form id="searchForm">
      <select id="search_type">
        <option value="games">Games</option>
        <option value="game_collections">Game Collections</option>
        <option value="game_franchises">Game Franchises</option>
        <option selected value="movies">Movies</option>
        <option value="movie_collections">Movie Collections</option>
        <option value="tv_shows">TV Shows</option>
      </select>
      <input id="search_term" value="goldeneye">
      <input id="include_missing" type="checkbox" checked>
      <input id="checked_radio" type="radio" value="checked" checked>
      <input id="unchecked_radio" type="radio" value="unchecked">
      <textarea id="notes">note text</textarea>
      <input id="search_button" type="button" value="Search">
      <input id="submit_button" type="submit" value="Submit">
    </form>
    <div id="search-container"></div>
    <section id="Theme Types">
      <button type="button" class="theme-type-card" data-theme-type="games" aria-pressed="false">Games</button>
      <button type="button" class="theme-type-card" data-theme-type="game_collections" aria-pressed="false">
        Game Collections
      </button>
      <button type="button" class="theme-type-card" data-theme-type="game_franchises" aria-pressed="false">
        Game Franchises
      </button>
      <button type="button" class="theme-type-card" data-theme-type="movies" aria-pressed="false">Movies</button>
      <button type="button" class="theme-type-card" data-theme-type="movie_collections" aria-pressed="false">
        Movie Collections
      </button>
      <button type="button" class="theme-type-card" data-theme-type="tv_shows" aria-pressed="false">TV Shows</button>
    </section>
    <section id="Games" class="d-none"><div id="games-container"></div></section>
    <section id="Game Collections" class="d-none"><div id="game-collections-container"></div></section>
    <section id="Game Franchises" class="d-none"><div id="game-franchises-container"></div></section>
    <section id="Movies" class="d-none"><div id="movies-container"></div></section>
    <section id="Movie Collections" class="d-none"><div id="movie-collections-container"></div></section>
    <section id="TV Shows" class="d-none"><div id="tv-shows-container"></div></section>
  `
}

/**
 * Build the page nodes expected by yt.js.
 *
 * @returns {void}
 */
function buildYouTubeDocument() {
  const template = require('node:fs').readFileSync(
    require.resolve('../gh-pages-template/_includes/player-navbar.html'), 'utf8'
  )
  // jsdom reads the source without running Jekyll. Supply the control rendered by Jackal.
  const closeButton = '{% include jackal/close-button.html id="close-player" label="Close player" %}'
  expect(template).toContain(closeButton)
  document.body.innerHTML = template.replace(closeButton, '<button type="button" id="close-player">×</button>')
}

/**
 * Return paginated list data for the item loader JSON request mock.
 *
 * @param {string} path Request path.
 * @returns {Object[]} Page item data.
 */
function getPageItems(path) {
  const fixturePath = path.replace(/^\/6732\//, '/ThemerrDB/')
  const pages = {
    '/ThemerrDB/games/all_page_1.json': [{id: 1638, title: 'GoldenEye 007'}],
    '/ThemerrDB/games/all_page_2.json': [{id: 42, title: 'Second Game'}],
    '/ThemerrDB/game_collections/all_page_1.json': [{id: 326, title: 'James Bond'}],
    '/ThemerrDB/game_franchises/all_page_1.json': [{id: 37, title: 'James Bond'}],
    '/ThemerrDB/movies/all_page_1.json': [
      {id: 710, title: 'GoldenEye'},
      {id: 999, title: 'Unrelated Movie'},
      {id: 278, title: 'The Shawshank Redemption'}
    ],
    '/ThemerrDB/movie_collections/all_page_1.json': [{id: 645, title: 'James Bond Collection'}],
    '/ThemerrDB/tv_shows/all_page_1.json': [{id: 1930, title: 'The Beverly Hillbillies'}]
  }
  return pages[fixturePath]
}

/**
 * Return item detail data for the item loader JSON request mock.
 *
 * @param {string} url Request URL.
 * @returns {Object} Item detail data.
 */
function getItemDetails(url) {
  const path = new URL(url, TEST_URL_BASE).pathname
  const details = {
    '/igdb/37.json': {
      id: 37,
      name: 'James Bond',
      url: 'https://www.igdb.com/franchises/james-bond',
      youtube_theme_url: 'https://youtu.be/franchise'
    },
    '/igdb/42.json': {
      cover: {url: '//images.igdb.com/igdb/image/upload/t_thumb/co2.jpg'},
      id: 42,
      name: 'Second Game',
      summary: 'Another game summary.',
      url: 'https://www.igdb.com/games/second-game',
      youtube_theme_url: 'https://www.youtube.com/watch?v=second'
    },
    '/igdb/404.json': {
      id: 404,
      youtube_theme_url: 'https://www.youtube.com/watch?v=unknown'
    },
    '/igdb/326.json': {
      id: 326,
      name: 'James Bond',
      url: 'https://www.igdb.com/collections/james-bond',
      youtube_theme_url: 'https://www.youtube.com/watch?v=collection'
    },
    '/igdb/1638.json': {
      cover: {url: '//images.igdb.com/igdb/image/upload/t_thumb/co1.jpg'},
      id: 1638,
      name: 'GoldenEye 007',
      release_dates: [{y: 1997}, {}, {y: 1995}, {y: 1996}],
      summary: 'A game summary.',
      url: 'https://www.igdb.com/games/goldeneye-007',
      youtube_theme_url: 'https://www.youtube.com/watch?v=game&list=example'
    },
    '/themoviedb/645.json': {
      id: 645,
      name: 'James Bond Collection',
      overview: 'A collection summary.',
      poster_path: '/james-bond.jpg',
      youtube_theme_url: 'https://www.youtube.com/watch?v=tmdbcollection'
    },
    '/themoviedb/278.json': {
      id: 278,
      release_date: '1994-09-23',
      title: 'The Shawshank Redemption',
      youtube_theme_url: 'https://youtu.be/movie'
    },
    '/themoviedb/710.json': {
      id: 710,
      overview: 'A movie summary.',
      poster_path: '/goldeneye.jpg',
      release_date: '1995-11-16',
      title: 'GoldenEye',
      youtube_theme_url: 'https://www.youtube.com/watch?v=movie'
    },
    '/themoviedb/999.json': {
      id: 999,
      overview: 'Another movie summary.',
      poster_path: '/unrelated.jpg',
      release_date: '2001-01-01',
      title: 'Unrelated Movie',
      youtube_theme_url: 'https://www.youtube.com/watch?v=other'
    },
    '/themoviedb/1930.json': {
      first_air_date: '1962-09-26',
      id: 1930,
      name: 'The Beverly Hillbillies',
      overview: 'A TV show summary.',
      poster_path: '/beverly-hillbillies.jpg',
      youtube_theme_url: 'https://www.youtube.com/watch?v=tvshow'
    }
  }
  return Object.entries(details).find(([suffix]) => path.endsWith(suffix))?.[1]
}

/**
 * Return a JSON response fixture for an item loader request.
 *
 * @param {string} url Request URL.
 * @returns {{body: Object|Object[], status: number}} Mock response.
 */
function getJsonFixture(url) {
  const path = new URL(url, TEST_URL_BASE).pathname
  if (path.endsWith('/pages.json')) {
    return {body: {pages: path.includes('/games/') ? 2 : 1}, status: 200}
  }

  const pageItems = getPageItems(path)
  if (pageItems) {
    return {body: pageItems, status: 200}
  }

  const itemDetails = getItemDetails(url)
  if (itemDetails) {
    return {body: itemDetails, status: 200}
  }

  return {body: {error: `Unexpected JSON url: ${url}`}, status: 404}
}

/**
 * Install a raw XMLHttpRequest mock used by the browser scripts.
 *
 * @returns {{requests: Object[], xhr: jest.Mock}} Request mock state.
 */
function mockJsonRequests() {
  const requests = []

  class MockXMLHttpRequest {
    async = true
    listeners = {}
    method = null
    responseText = ''
    responseURL = ''
    status = 0
    url = ''

    constructor() {
      requests.push(this)
    }

    addEventListener(eventName, callback) {
      this.listeners[eventName] = callback
    }

    open(method, url, async = true) {
      this.async = async
      this.method = method
      this.responseURL = url
      this.url = url
    }

    send() {
      const response = getJsonFixture(this.url)
      this.responseText = JSON.stringify(response.body)
      this.status = response.status

      if (this.async && this.listeners.load) {
        this.listeners.load()
      }
    }
  }

  globalThis.XMLHttpRequest = jest.fn(() => new MockXMLHttpRequest())

  return {requests, xhr: globalThis.XMLHttpRequest}
}

/**
 * Load item_loader.js after test globals are prepared.
 *
 * @param {{readyState?: string}} options Loader options.
 * @returns {{requests: Object[], timeoutCallbacks: Function[], xhr: jest.Mock}} Script test state.
 */
function loadItemLoader(options = {}) {
  const readyState = options.readyState || 'loading'
  const timeoutCallbacks = []
  const {requests, xhr} = mockJsonRequests()

  if (Object.hasOwn(options, 'basePath')) {
    globalThis.THEMERRDB_CONFIG = {base_path: options.basePath}
  } else {
    delete globalThis.THEMERRDB_CONFIG
  }

  Object.defineProperty(document, 'readyState', {
    configurable: true,
    value: readyState
  })

  jest.spyOn(Date, 'now').mockReturnValue(123456789)
  jest.spyOn(console, 'log').mockImplementation(() => {})
  jest.spyOn(globalThis, 'setTimeout').mockImplementation(callback => {
    timeoutCallbacks.push(callback)
    return 0
  })
  globalThis.changeVideo = jest.fn()
  globalThis.fetch = jest.fn(async url => {
    const type = new URL(url, TEST_URL_BASE).pathname.split('/').pop().replace('.json', '')
    return {ok: true, json: async () => getPageItems(`/ThemerrDB/${type}/all_page_1.json`)}
  })
  globalThis.levenshteinDistance = jest.fn((searchTerm, title) => (
    title.includes(searchTerm) ? 100 : 20
  ))
  globalThis.rankingSorter = jest.fn((scoreKey, titleKey) => (left, right) => (
    right[scoreKey] - left[scoreKey] || left[titleKey].localeCompare(right[titleKey])
  ))

  require(ITEM_LOADER_PATH)
  if (readyState === 'loading') {
    document.dispatchEvent(new Event('DOMContentLoaded'))
  }

  return {requests, timeoutCallbacks, xhr}
}

/**
 * Find a captured request by pathname.
 *
 * @param {Object[]} requests Captured requests.
 * @param {string} pathname Expected URL pathname.
 * @returns {Object|undefined} Matching request.
 */
function findRequest(requests, pathname) {
  return requests.find(request => new URL(request.url, TEST_URL_BASE).pathname === pathname)
}

describe('gh-pages item loader', () => {
  beforeEach(() => {
    jest.resetModules()
    globalThis.history.replaceState(null, '', '/')
    buildItemLoaderDocument()
  })

  afterEach(() => {
    jest.restoreAllMocks()
    delete globalThis.changeVideo
    delete globalThis.fetch
    delete globalThis.levenshteinDistance
    delete globalThis.rankingSorter
    delete globalThis.run_search
    delete globalThis.THEMERRDB_CONFIG
    delete globalThis.themerrItemLoader
    delete globalThis.XMLHttpRequest
  })

  test('selects theme categories and lazy-loads every item type', () => {
    const {requests, timeoutCallbacks, xhr} = loadItemLoader()

    expect(globalThis.$).toBeUndefined()
    expect(xhr).not.toHaveBeenCalled()
    expect(globalThis.themerrItemLoader.get_active_type()).toBeNull()
    expect(document.getElementById('games-container').textContent).toBe('')
    expect(globalThis.themerrItemLoader.content_section_ids).toEqual([
      'Games',
      'Game Collections',
      'Game Franchises',
      'Movies',
      'Movie Collections',
      'TV Shows'
    ])
    expect(globalThis.themerrItemLoader.normalize_theme_type('TV Shows')).toBe('tv_shows')
    expect(globalThis.themerrItemLoader.get_type_from_hash('#Movie%20Collections')).toBe('movie_collections')
    expect(globalThis.themerrItemLoader.get_type_from_hash('#game-franchises')).toBe('game_franchises')
    expect(globalThis.themerrItemLoader.get_type_from_hash('#missing')).toBeNull()
    expect(globalThis.themerrItemLoader.types_dict.games.base_url).toBe('/ThemerrDB/games/')

    document.querySelector('[data-theme-type="games"]').click()

    expect(findRequest(requests, '/ThemerrDB/games/pages.json').async).toBe(false)
    expect(findRequest(requests, '/ThemerrDB/games/pages.json').url).toBe('/ThemerrDB/games/pages.json?_=123456789')
    expect(findRequest(requests, '/ThemerrDB/games/all_page_1.json').method).toBe('GET')
    expect(requests.every(request => new URL(request.url, TEST_URL_BASE).searchParams.get('_') === '123456789'))
      .toBe(true)
    expect(globalThis.themerrItemLoader.get_active_type()).toBe('games')
    expect(globalThis.location.hash).toBe('#Games')
    expect(globalThis.themerrItemLoader.get_type_section('games')).toBe(document.getElementById('Games'))
    expect(document.querySelector('[data-theme-type="games"]').getAttribute('aria-pressed')).toBe('true')
    expect(document.querySelector('[data-theme-type="movies"]').getAttribute('aria-pressed')).toBe('false')
    expect(document.getElementById('Games').classList.contains('d-none')).toBe(false)
    expect(document.getElementById('Movies').classList.contains('d-none')).toBe(true)
    expect(document.getElementById('games-container').textContent).toContain('GoldenEye 007 (1995)')
    expect(document.querySelector('#games-container a[href*="/issues/new"]').href)
      .toContain('https://github.com/Themerr/ThemerrDB/issues/new?')

    document.querySelector('.play-theme').click()

    expect(globalThis.changeVideo).toHaveBeenCalledWith('game', 'GoldenEye 007', document.querySelector('.play-theme'))

    globalThis.dispatchEvent(new Event('scroll'))
    globalThis.dispatchEvent(new Event('scroll'))
    for (const callback of timeoutCallbacks) {
      callback()
    }
    const gamesLoadMoreButton = document.querySelector('#games-container .btn-warning')
    gamesLoadMoreButton.disabled = false
    gamesLoadMoreButton.click()
    Object.defineProperty(globalThis, 'innerHeight', {configurable: true, value: 1000})
    globalThis.dispatchEvent(new Event('scroll'))
    Object.defineProperty(globalThis, 'innerHeight', {configurable: true, value: -1})
    globalThis.dispatchEvent(new Event('scroll'))

    expect(findRequest(requests, '/ThemerrDB/games/all_page_2.json')).toBeDefined()

    globalThis.themerrItemLoader.show_theme_type('games')
    globalThis.themerrItemLoader.show_theme_type('game_collections')

    expect(document.getElementById('Games').classList.contains('d-none')).toBe(true)
    expect(document.getElementById('game-collections-container').textContent).toContain('James Bond')

    expect(document.getElementById('game-collections-container').textContent).not.toContain('null')
    expect(document.querySelector('#game-collections-container .theme-poster')).toBeNull()
    globalThis.themerrItemLoader.show_theme_type('game_franchises')

    expect(document.getElementById('game-franchises-container').textContent).toContain('James Bond')
    expect(document.getElementById('game-franchises-container').querySelector('a[href*="GAME%20FRANCHISE"]'))
      .not.toBeNull()

    document.getElementById('Movies').scrollIntoView = jest.fn()
    globalThis.themerrItemLoader.show_theme_type('movies', true)

    expect(document.getElementById('Movies').scrollIntoView).toHaveBeenCalledWith({
      behavior: 'smooth',
      block: 'start'
    })
    expect(document.getElementById('movies-container').textContent).toContain('GoldenEye (1995)')
    for (const [type, label, asset] of [['movies', 'TMDB', 'tmdb.svg'], ['games', 'IGDB', 'igdb.jpg']]) {
      const provider = document.querySelector(`#${type}-container .theme-actions .provider-link`)
      const logo = provider.querySelector('img')
      expect(logo.getAttribute('src')).toBe(`/ThemerrDB/assets/img/${asset}`)
      expect(logo.alt).toBe(label)
      logo.dispatchEvent(new Event('error'))
      expect(provider.textContent).toBe(label)
    }

    globalThis.themerrItemLoader.show_theme_type('movie_collections')

    expect(document.getElementById('movie-collections-container').textContent)
      .toContain('James Bond Collection')

    globalThis.themerrItemLoader.show_theme_type('tv_shows')
    globalThis.dispatchEvent(new Event('scroll'))

    expect(document.getElementById('tv-shows-container').textContent).toContain('The Beverly Hillbillies (1962)')

    globalThis.themerrItemLoader.show_theme_type('unknown')

    const fallbackContainer = document.createElement('div')
    globalThis.themerrItemLoader.types_dict.unknown = {
      base_url: 'https://themerr.lizardbyte.dev/ThemerrDB/unknown/',
      container: fallbackContainer,
      database: 'igdb'
    }
    globalThis.themerrItemLoader.populate_results('unknown', [{id: 404, title: 'Unknown'}], fallbackContainer)

    expect(fallbackContainer.textContent).toContain('Unknown')
    globalThis.themerrItemLoader.populate_results('games', [{id: 42}], fallbackContainer)
    expect(fallbackContainer.querySelector('.theme-result:last-child h3').textContent).toBe('Second Game')
  })

  test('serializes form data, searches cached items, and clears results', async () => {
    const {requests} = loadItemLoader()

    globalThis.themerrItemLoader.show_theme_type('movies')

    const submit = new Event('submit', {bubbles: true, cancelable: true})
    document.getElementById('searchForm').dispatchEvent(submit)
    expect(submit.defaultPrevented).toBe(true)
    await globalThis.run_search()
    expect(globalThis.fetch).toHaveBeenCalledTimes(1)

    const formData = globalThis.themerrItemLoader.get_search_form_data()
    expect(formData.get('search_type')).toBe('movies')
    expect(formData.get('include_missing')).toBe('true')
    expect(formData.get('checked_radio')).toBe('checked')
    expect(formData.get('unchecked_radio')).toBeNull()
    expect(formData.get('notes')).toBe('note text')
    expect(formData.get('search_button')).toBeNull()
    expect(formData.get('submit_button')).toBeNull()
    expect(globalThis.levenshteinDistance).not.toHaveBeenCalledWith('goldeneye', 'goldeneye')
    expect(globalThis.levenshteinDistance).toHaveBeenCalledWith('goldeneye', 'unrelated movie')
    expect(document.getElementById('Theme Types').classList.contains('d-none')).toBe(true)
    expect(document.getElementById('Movies').classList.contains('d-none')).toBe(true)
    expect(document.getElementById('search-container').textContent).toContain('GoldenEye (1995)')
    expect(document.getElementById('search-container').textContent).not.toContain('Unrelated Movie')
    expect(findRequest(requests, '/ThemerrDB/movies/all_page_1.json')).toBeDefined()

    globalThis.themerrItemLoader.load_search_items('movies')
    const field = document.getElementById('search_term')
    field.dispatchEvent(new Event('input'))
    expect(document.getElementById('search-container').textContent).toContain('GoldenEye (1995)')
    field.value = ''
    field.dispatchEvent(new Event('input'))

    expect(document.getElementById('search-container').textContent).toBe('')
    expect(document.getElementById('Theme Types').classList.contains('d-none')).toBe(false)
    expect(document.getElementById('Movies').classList.contains('d-none')).toBe(false)
  })

  test.each([
    ['movies', 'GoldenEye', 'GoldenEye (1995)'],
    ['games', 'GoldenEye', 'GoldenEye 007 (1995)'],
    ['game_collections', 'Bond', 'James Bond'],
    ['game_franchises', 'James', 'James Bond'],
    ['movie_collections', 'Bond', 'James Bond Collection'],
    ['tv_shows', 'Beverly', 'The Beverly Hillbillies (1962)']
  ])('loads one index and only matching details for %s', async (type, query, expected) => {
    const {requests} = loadItemLoader({basePath: '6732'})
    document.getElementById('search_type').value = type
    document.getElementById('search_term').value = query
    const container = document.getElementById('search-container')
    const search = globalThis.run_search()
    expect(container.querySelector('[role=status]').textContent).toBe('Searching…')
    expect(requests).toHaveLength(0)
    await search

    expect(globalThis.fetch).toHaveBeenCalledWith(`/6732/assets/search/${type}.json?_=123456789`)
    expect(container.querySelector('h3').textContent).toBe(expected)
    expect(requests).toHaveLength(1)
    expect(requests[0].async).toBe(true)
    document.getElementById('search_term').value = 'no matching title'
    await globalThis.run_search()
    expect(container.textContent).toBe('No matching titles.')
    expect(globalThis.fetch).toHaveBeenCalledTimes(1)
    expect(requests).toHaveLength(1)
  })

  test('finds Shawshank even when its full-title similarity is below the fuzzy cutoff', async () => {
    const {requests} = loadItemLoader()
    globalThis.levenshteinDistance.mockReturnValue(37.5)
    const field = document.getElementById('search_term')
    for (const query of ['Shawshank', '  THE   sháwshank-redemption  ']) {
      field.value = query
      await globalThis.run_search()
      expect(document.querySelector('#search-container h3')?.textContent).toBe('The Shawshank Redemption (1994)')
    }
    expect(requests.every(request => request.async && request.url.includes('/themoviedb/278.json'))).toBe(true)
  })

  test('ranks literal matches ahead of fuzzy matches without changing the index', async () => {
    loadItemLoader()
    const titles = ['Shawshankville', 'The Shawshank Redemption', 'SHÁWSHANK', 'Shawshonk', 'It']
    globalThis.fetch.mockResolvedValue({ok: true, json: async () => titles.map((title, id) => ({title, id}))})
    globalThis.levenshteinDistance.mockReturnValue(90)
    const loader = globalThis.themerrItemLoader
    const items = await loader.load_search_items('movies')
    const results = await loader.get_search_results(items, 'shawshank', document.body)
    expect(results.map(item => item.id)).toEqual([2, 1, 0, 3])
    expect(globalThis.levenshteinDistance).toHaveBeenCalledTimes(1)
    expect(items.every(item => !Object.hasOwn(item, 'score'))).toBe(true)

    document.getElementById('search_term').value = '  THE   sháwshank-redemption  '
    await globalThis.run_search()
    expect(document.querySelector('#search-container .theme-result').textContent)
      .toBe('Could not load The Shawshank Redemption. Please try again.')
  })

  test('paginates details and keeps hidden browse lists idle while scrolling', async () => {
    const {requests} = loadItemLoader()
    globalThis.themerrItemLoader.show_theme_type('games')
    const titles = Array.from({length: 11}, () => ({id: 710, title: 'GoldenEye'}))
    globalThis.fetch.mockResolvedValue({ok: true, json: async () => titles})
    const before = requests.length
    await globalThis.run_search()
    globalThis.dispatchEvent(new Event('scroll'))
    const more = document.querySelector('#search-container button.btn-primary:not(.play-theme)')
    expect(more.isConnected).toBe(true)
    expect(requests.length - before).toBe(10)
    more.click()
    expect(more.isConnected).toBe(false)
    expect(requests.length - before).toBe(11)
  })

  test('keeps keyboard focus on the first new result on intermediate and final pages', async () => {
    const {xhr} = loadItemLoader()
    const titles = Array.from({length: 21}, (_, i) => ({id: 710, title: `GoldenEye ${i + 10}`}))
    globalThis.fetch.mockResolvedValue({ok: true, json: async () => titles})
    const field = document.getElementById('search_term')
    field.focus()
    await globalThis.run_search()
    expect(document.activeElement).toBe(field)

    const more = document.querySelector('#search-container button.btn-primary:not(.play-theme)')
    // Empty cards are hidden by the site stylesheet until the detail response arrives.
    const delayed = new globalThis.XMLHttpRequest()
    const finish = delayed.send.bind(delayed)
    delayed.send = jest.fn()
    xhr.mockReturnValueOnce(delayed)
    more.focus()
    more.click()
    const first = document.querySelectorAll('#search-container .theme-result')[10]
    expect(document.activeElement).toBe(first)
    expect(first.tabIndex).toBe(-1)
    expect(first.getAttribute('role')).toBe('group')
    expect(first.getAttribute('aria-label')).toBe('GoldenEye 20')
    expect(first.textContent).toBe('GoldenEye 20')
    finish()
    expect(document.activeElement).toBe(first)
    expect(first.textContent).not.toContain('GoldenEye 20')
    expect(first.querySelector('h3').textContent).toBe('GoldenEye (1995)')

    more.focus()
    more.click()
    expect(more.isConnected).toBe(false)
    expect(document.activeElement).toBe(document.querySelectorAll('#search-container .theme-result')[20])
    expect(document.activeElement.getAttribute('aria-label')).toBe('GoldenEye 30')
  })

  test('retries a failed index and caches an empty one', async () => {
    loadItemLoader()
    globalThis.fetch.mockResolvedValueOnce({ok: false, status: 503})
      .mockRejectedValueOnce(new Error('Offline'))
      .mockResolvedValueOnce({ok: true, json: async () => []})
    const container = document.getElementById('search-container')
    for (let i = 0; i < 2; i++) {
      await globalThis.run_search()
      expect(container.textContent).toContain('Please try again')
    }
    await globalThis.run_search()
    await globalThis.run_search()
    expect(container.textContent).toBe('No matching titles.')
    expect(globalThis.fetch).toHaveBeenCalledTimes(3)
  })

  test('ignores a superseded category even when the first response arrives last', async () => {
    const {requests} = loadItemLoader()
    let finish
    globalThis.fetch.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const select = document.getElementById('search_type')
    select.dispatchEvent(new Event('change'))
    expect(globalThis.fetch).not.toHaveBeenCalled()
    const first = globalThis.run_search()
    select.value = 'games'
    select.dispatchEvent(new Event('change'))
    await globalThis.run_search()
    finish({ok: true, json: async () => [{id: 710, title: 'GoldenEye'}]})
    await first
    expect(requests).toHaveLength(1)
    expect(document.querySelector('#search-container h3').textContent).toBe('GoldenEye 007 (1995)')
  })

  test('yields while scoring and cancels work after clearing the field', async () => {
    const {timeoutCallbacks, requests} = loadItemLoader()
    const titles = Array.from({length: 201}, () => ({id: 710, title: 'GoldenEye'}))
    globalThis.fetch.mockResolvedValue({ok: true, json: async () => titles})
    const loader = globalThis.themerrItemLoader
    await loader.load_search_items('movies')
    const first = globalThis.run_search()
    await Promise.resolve()
    document.getElementById('search_term').value = ''
    await globalThis.run_search()
    timeoutCallbacks.pop()()
    await first
    expect(requests).toHaveLength(0)
    expect(document.getElementById('search-container').textContent).toBe('')
    document.getElementById('search_term').value = 'GoldenEye'
    const second = globalThis.run_search()
    await Promise.resolve()
    timeoutCallbacks.pop()()
    await second
    expect(requests).toHaveLength(10)
  })

  test('skips empty searches', () => {
    loadItemLoader()
    globalThis.themerrItemLoader.set_content_sections_hidden(false)
    document.getElementById('search_term').value = ''

    globalThis.run_search()

    expect(document.getElementById('Theme Types').classList.contains('d-none')).toBe(false)
    expect(document.getElementById('Movies').classList.contains('d-none')).toBe(true)
    expect(document.getElementById('search-container').textContent).toBe('')
  })

  test('opens a theme category from the location hash', () => {
    globalThis.history.replaceState(null, '', '/#TV%20Shows')

    loadItemLoader()

    expect(globalThis.themerrItemLoader.get_active_type()).toBe('tv_shows')
    expect(document.getElementById('TV Shows').classList.contains('d-none')).toBe(false)
    expect(document.getElementById('tv-shows-container').textContent).toContain('The Beverly Hillbillies (1962)')
  })

  test('uses the injected Read the Docs version path for JSON requests', () => {
    globalThis.history.replaceState(null, '', '/6732/')

    const {requests} = loadItemLoader({basePath: '6732'})

    expect(globalThis.themerrItemLoader.types_dict.games.base_url).toBe('/6732/games/')
    document.querySelector('[data-theme-type="games"]').click()

    expect(findRequest(requests, '/6732/games/pages.json').url).toBe('/6732/games/pages.json?_=123456789')
    expect(findRequest(requests, '/6732/games/all_page_1.json')).toBeDefined()
    expect(() => globalThis.themerrItemLoader.get_trusted_json_url('/ThemerrDB/games/pages.json'))
      .toThrow('Untrusted JSON request URL: /ThemerrDB/games/pages.json')
  })

  test('initializes immediately when loaded after DOM ready', () => {
    globalThis.history.replaceState(null, '', '/#Movies')

    loadItemLoader({readyState: 'complete'})

    expect(globalThis.themerrItemLoader.get_active_type()).toBe('movies')
    expect(document.getElementById('Movies').classList.contains('d-none')).toBe(false)
    expect(document.getElementById('movies-container').textContent).toContain('GoldenEye (1995)')
  })

  test('throws when a JSON request fails', () => {
    loadItemLoader()

    expect(() => globalThis.themerrItemLoader.get_trusted_json_url('https://example.invalid/missing.json'))
      .toThrow('Untrusted JSON request URL: https://example.invalid/missing.json')
    expect(() => globalThis.themerrItemLoader.get_trusted_json_url('https://themerr.lizardbyte.dev/other/missing.json'))
      .toThrow('Untrusted JSON request URL: https://themerr.lizardbyte.dev/other/missing.json')
    expect(globalThis.themerrItemLoader.get_trusted_json_url('https://themerr.lizardbyte.dev/ThemerrDB/games/pages.json'))
      .toBe('/ThemerrDB/games/pages.json?_=123456789')
    expect(() => globalThis.themerrItemLoader.request_json({
      success: jest.fn(),
      url: '/ThemerrDB/missing.json'
    })).toThrow('Failed to load JSON from /ThemerrDB/missing.json?_=123456789: 404')
    expect(() => globalThis.themerrItemLoader.request_json({
      async: false,
      success: jest.fn(),
      url: '/ThemerrDB/missing.json'
    })).toThrow('Failed to load JSON from /ThemerrDB/missing.json?_=123456789: 404')
  })
})

describe('gh-pages YouTube player', () => {
  beforeEach(() => {
    jest.resetModules()
    buildYouTubeDocument()
  })

  afterEach(() => {
    jest.restoreAllMocks()
    delete globalThis.changeVideo
  })

  test('only loads the selected theme, replaces it and stops playback on close', () => {
    require(YOUTUBE_PLAYER_PATH)
    const panel = document.getElementById('player-navbar')
    const trigger = document.createElement('button')
    document.body.appendChild(trigger)
    expect(panel.hidden).toBe(true)
    expect(panel.querySelector('iframe')).toBeNull()

    globalThis.changeVideo('first', 'GoldenEye 007', trigger)
    expect(panel.hidden).toBe(false)
    const first = panel.querySelector('iframe')
    expect(first.src).toBe('https://www.youtube.com/embed/first?autoplay=1&playsinline=1')
    expect(first.title).toBe('GoldenEye 007 theme')
    expect(document.activeElement).toBe(document.getElementById('close-player'))

    globalThis.changeVideo('second', 'James Bond', trigger)
    expect(first.isConnected).toBe(false)
    expect(panel.querySelectorAll('iframe')).toHaveLength(1)
    expect(panel.querySelector('a').href).toBe('https://www.youtube.com/watch?v=second')
    expect(panel.querySelector('#player-title').textContent).toBe('James Bond')
    document.getElementById('close-player').click()
    expect(panel.hidden).toBe(true)
    expect(panel.querySelector('iframe')).toBeNull()
    expect(document.activeElement).toBe(trigger)
  })
})
