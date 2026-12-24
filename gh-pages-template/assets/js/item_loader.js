/* global changeVideo, document, window, XMLHttpRequest */
/**
 * @file Loads ThemerrDB static site item cards and search results.
 */

/**
 * GitHub organization that owns the database repository.
 *
 * @type {string}
 */
let org_name = "Themerr"

/**
 * Runtime configuration injected by Jekyll.
 *
 * @type {{base_path?: string}}
 */
let themerr_config = globalThis.THEMERRDB_CONFIG || {}

/**
 * Repository or local folder that contains database assets.
 *
 * @type {string}
 */
let themerr_database = "ThemerrDB"
// For local testing, serve the generated site from a root that exposes this path.
// themerr_database = "database"

/**
 * Normalize a Jekyll base path for JSON requests.
 *
 * @param {string|undefined} base_path Jekyll base URL.
 * @returns {string} Normalized path with no trailing slash.
 */
let normalize_base_path = function (base_path) {
    let normalized = `/${base_path || ""}`.replaceAll(/\/+/g, "/").replace(/\/$/, "")

    return normalized || `/${themerr_database}`
}

/**
 * Base path for database assets in the current site build.
 *
 * @type {string}
 */
let base_path = normalize_base_path(themerr_config.base_path)

/**
 * Base URL for database assets in the current site build.
 *
 * @type {string}
 */
let base_url = base_path

/**
 * Origin used only to normalize and validate site-local JSON paths.
 *
 * @type {string}
 */
let trusted_json_url_origin = window.location.origin

/**
 * URL path prefix that browser JSON requests are allowed to target.
 *
 * @type {string}
 */
let trusted_json_path_prefix = `${base_path}/`

/**
 * Run a callback when the document can be queried safely.
 *
 * @param {Function} callback Initialization callback.
 * @returns {void}
 */
let on_document_ready = function (callback) {
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", callback, {once: true})
        return
    }

    callback()
}


/**
 * Validate and normalize a JSON request URL.
 *
 * @param {string} url JSON request URL.
 * @returns {string} Trusted URL with a cache-busting parameter.
 */
let get_trusted_json_url = function (url) {
    let json_url = new URL(url, trusted_json_url_origin)

    if (json_url.origin !== trusted_json_url_origin || !json_url.pathname.startsWith(trusted_json_path_prefix)) {
        throw new Error(`Untrusted JSON request URL: ${url}`)
    }

    json_url.searchParams.set("_", Date.now().toString())

    return `${json_url.pathname}${json_url.search}`
}


/**
 * Parse a completed JSON request.
 *
 * @param {XMLHttpRequest} request Completed request.
 * @returns {Object|Object[]} Parsed JSON response.
 */
let get_json_response = function (request) {
    if (Math.floor(request.status / 100) !== 2) {
        throw new Error(`Failed to load JSON from ${request.responseURL}: ${request.status}`)
    }

    return JSON.parse(request.responseText)
}


/**
 * Load JSON with raw browser APIs.
 *
 * @param {{async?: boolean, success: Function, error?: Function, url: string}} options Request options.
 * @returns {void}
 */
let request_json = function (options) {
    let async = options.async !== false
    let url = get_trusted_json_url(options.url)
    let request = new XMLHttpRequest()

    request.open("GET", url, async)
    if (async) {
        request.addEventListener("load", function () {
            try {
                options.success(get_json_response(request))
            } catch (error) {
                if (!options.error) {
                    throw error
                }
                options.error()
            }
        })
        if (options.error) {
            request.addEventListener("error", options.error)
        }
    }

    request.send()
    if (!async) {
        options.success(get_json_response(request))
    }
}


/**
 * Display configuration for each database category.
 *
 * @type {Object.<string, {
 *   base_url: string,
 *   container: HTMLElement,
 *   database: string,
 *   initialized: boolean,
 *   section_id: string,
 *   title: string
 * }>}
 */
let types_dict = {
    "games": {
        "base_url": `${base_url}/games/`,
        "container": document.getElementById("games-container"),
        "database": "igdb",
        "initialized": false,
        "section_id": "Games",
        "title": "Games",
    },
    "game_collections": {
        "base_url": `${base_url}/game_collections/`,
        "container": document.getElementById("game-collections-container"),
        "database": "igdb",
        "initialized": false,
        "section_id": "Game Collections",
        "title": "Game Collections",
    },
    "game_franchises": {
        "base_url": `${base_url}/game_franchises/`,
        "container": document.getElementById("game-franchises-container"),
        "database": "igdb",
        "initialized": false,
        "section_id": "Game Franchises",
        "title": "Game Franchises",
    },
    "movies": {
        "base_url": `${base_url}/movies/`,
        "container": document.getElementById("movies-container"),
        "database": "themoviedb",
        "initialized": false,
        "section_id": "Movies",
        "title": "Movies",
    },
    "movie_collections": {
        "base_url": `${base_url}/movie_collections/`,
        "container": document.getElementById("movie-collections-container"),
        "database": "themoviedb",
        "initialized": false,
        "section_id": "Movie Collections",
        "title": "Movie Collections",
    },
    "tv_shows": {
        "base_url": `${base_url}/tv_shows/`,
        "container": document.getElementById("tv-shows-container"),
        "database": "themoviedb",
        "initialized": false,
        "section_id": "TV Shows",
        "title": "TV Shows",
    }
}


/**
 * Top-level content sections hidden while search results are visible.
 *
 * @type {string[]}
 */
let content_section_ids = Object.values(types_dict).map(type_config => type_config['section_id'])

/**
 * Currently selected theme category.
 *
 * @type {string|null}
 */
let active_type = null


/**
 * Return the currently selected theme category.
 *
 * @returns {string|null} Active theme category key.
 */
let get_active_type = function () {
    return active_type
}


/**
 * Return the section element for a category.
 *
 * @param {string} type Database category key from `types_dict`.
 * @returns {HTMLElement|null} Matching section element.
 */
let get_type_section = function (type) {
    return document.getElementById(types_dict[type]['section_id'])
}


/**
 * Normalize a category label for hash comparisons.
 *
 * @param {string} value Category label or hash value.
 * @returns {string} Normalized category token.
 */
let normalize_theme_type = function (value) {
    return value.toLowerCase().replaceAll(/[\s-]+/g, "_")
}


/**
 * Return the category key represented by a URL hash.
 *
 * @param {string} hash Current location hash.
 * @returns {string|null} Matching category key.
 */
let get_type_from_hash = function (hash) {
    let normalized_hash = normalize_theme_type(decodeURIComponent(hash.replace(/^#/, "")))
    for (let type in types_dict) {
        let type_config = types_dict[type]
        if (
            normalized_hash === normalize_theme_type(type) ||
            normalized_hash === normalize_theme_type(type_config['section_id']) ||
            normalized_hash === normalize_theme_type(type_config['title'])
        ) {
            return type
        }
    }

    return null
}


/**
 * Show or hide the theme type card picker.
 *
 * @param {boolean} hidden Whether the picker should be hidden.
 * @returns {void}
 */
let set_theme_type_picker_hidden = function (hidden) {
    document.getElementById("Theme Types").classList.toggle("d-none", hidden)
}


/**
 * Update the selected visual state of theme type cards.
 *
 * @param {string|null} type Selected database category key.
 * @returns {void}
 */
let set_theme_type_card_selected = function (type) {
    for (let card of document.querySelectorAll(".theme-type-card")) {
        let selected = card.dataset.themeType === type
        card.setAttribute("aria-pressed", selected ? "true" : "false")
    }
}


/**
 * Show or hide the normal content sections.
 *
 * @param {boolean} hidden Whether the sections should be hidden.
 * @returns {void}
 */
let set_content_sections_hidden = function (hidden) {
    for (let section_id of content_section_ids) {
        let section = document.getElementById(section_id)
        let visible = !hidden && active_type !== null && section_id === types_dict[active_type]['section_id']
        section.classList.toggle("d-none", !visible)
    }
}


/**
 * Fetch the page count for a database category.
 *
 * @param {string} type Database category key from `types_dict`.
 * @returns {number} Total available pages.
 */
let load_total_pages = function (type) {
    let total_pages = 1
    request_json({
        async: false,
        url: `${types_dict[type]['base_url']}pages.json`,
        success: function (result) {
            total_pages = result['pages']
        }
    })

    return total_pages
}


/**
 * Append the load-more controls for a category.
 *
 * @param {string} type Database category key from `types_dict`.
 * @param {HTMLElement} item_type_container Container that receives item cards.
 * @param {number} total_pages Total available pages.
 * @returns {void}
 */
let append_load_more_controls = function (type, item_type_container, total_pages) {
    let page = 1

    let load_more_button_container = document.createElement("div")
    load_more_button_container.className = "d-flex justify-content-center"
    types_dict[type]['container'].appendChild(load_more_button_container)

    let load_more_button = document.createElement("button")
    load_more_button.innerHTML = "Load More"
    load_more_button.className = "btn btn-warning rounded-0"
    load_more_button_container.appendChild(load_more_button)

    let load_more_button_clicked = false
    window.addEventListener("scroll", function() {
        if (active_type !== type || document.getElementById("search-container").childElementCount) {
            return
        }

        let load_more_button_rect = load_more_button.getBoundingClientRect()
        if (!load_more_button_clicked && load_more_button_rect.top < window.innerHeight) {
            load_more_button_clicked = true
            load_more_button.click()

            setTimeout(function() {
                load_more_button_clicked = false
            }, 100)
        }
    })

    load_more_button.addEventListener("click", function() {
        if (page <= total_pages) {
            request_json({
                url: `${types_dict[type]['base_url']}all_page_${page}.json`,
                success: function (result) {
                    populate_results(type, result, item_type_container)
                },
            })

            page += 1
        }
        if (page > total_pages) {
            load_more_button.classList.add("d-none")
            load_more_button.disabled = true
        }
    })

    load_more_button.click()
}


/**
 * Initialize paginated item loading for one database category.
 *
 * @param {string} type Database category key from `types_dict`.
 * @returns {void}
 */
let initialize_type_loader = function (type) {
    if (types_dict[type]['initialized']) {
        return
    }

    types_dict[type]['initialized'] = true

    let total_pages = load_total_pages(type)
    let item_type_container = document.createElement("div")
    types_dict[type]['container'].appendChild(item_type_container)

    append_load_more_controls(type, item_type_container, total_pages)
}


/**
 * Select a theme category and load its items.
 *
 * @param {string} type Database category key from `types_dict`.
 * @param {boolean} scroll_to_section Whether to scroll to the selected section.
 * @returns {void}
 */
let show_theme_type = function (type, scroll_to_section = false) {
    if (!types_dict[type]) {
        return
    }

    active_type = type
    globalThis.history.replaceState(null, "", `#${encodeURIComponent(types_dict[type]['section_id'])}`)
    set_theme_type_card_selected(type)
    set_content_sections_hidden(false)
    initialize_type_loader(type)

    let section = get_type_section(type)
    if (scroll_to_section && typeof section.scrollIntoView === "function") {
        section.scrollIntoView({behavior: "smooth", block: "start"})
    }
}


/**
 * Attach category card click handlers and open direct hash links.
 *
 * @returns {void}
 */
let initialize_theme_type_cards = function () {
    for (let card of document.querySelectorAll(".theme-type-card")) {
        card.addEventListener("click", function () {
            show_theme_type(card.dataset.themeType, true)
        })
    }

    let hash_type = get_type_from_hash(globalThis.location.hash)
    if (hash_type !== null) {
        show_theme_type(hash_type)
    }
}


/**
 * Return the earliest available release year across all platforms.
 *
 * @param {Object[]} dates Game release records.
 * @returns {number|null} Earliest release year, if known.
 */
function first_release_year(dates) {
    let year = null
    for (const release of dates) {
        if (release.y && (year === null || release.y < year)) {
            year = release.y
        }
    }
    return year
}


/**
 * Render item cards into a category container.
 *
 * @param {string} type Database category key from `types_dict`.
 * @param {Object[]} result Items to render.
 * @param {HTMLElement} item_type_container Container that receives item cards.
 * @returns {void}
 */
let populate_results = function (type, result, item_type_container) {
    for (let item in result) {
        // create the container here, so that they are ordered properly
        // JSON requests are async by default, so the order is not guaranteed.
        let item_container = document.createElement("div")
        item_container.className = "theme-result card"
        item_type_container.appendChild(item_container)

        request_json({
            url: `${types_dict[type]['base_url']}/${types_dict[type]['database']}/${result[item]['id']}.json`,
            error: function () {
                item_container.textContent = `Could not load ${result[item].title}. Please try again.`
            },
            success: function (themerr_data) {
                let year = null
                let poster_src = themerr_data['poster_path'] &&
                    `https://image.tmdb.org/t/p/w185${themerr_data['poster_path']}`
                let title = result[item]['title']
                let summary = null
                let database_link_src = null
                let edit_link = null

                if (type === "games") {
                    year = first_release_year(themerr_data.release_dates || [])
                    poster_src = themerr_data.cover?.url.replace('/t_thumb/', '/t_cover_big/')
                    title = themerr_data['name']
                    summary = themerr_data['summary']
                    database_link_src = themerr_data['url']
                    edit_link = `https://github.com/${org_name}/${themerr_database}/issues/new?assignees=&labels=request-theme&template=theme.yml&title=${encodeURIComponent('[GAME]: ')}${encodeURIComponent(title)}&database_url=${encodeURIComponent(database_link_src)}`
                } else if (type === "game_collections" || type === "game_franchises") {
                    title = themerr_data['name']
                    database_link_src = themerr_data['url']
                    let issue_type = type === "game_franchises" ? "GAME FRANCHISE" : "GAME COLLECTION"
                    let issue_title = encodeURIComponent(`[${issue_type}]: `)
                    edit_link = `https://github.com/${org_name}/${themerr_database}/issues/new?assignees=&labels=request-theme&template=theme.yml&title=${issue_title}${encodeURIComponent(title)}&database_url=${encodeURIComponent(database_link_src)}`
                } else if (type === "movies") {
                    year = themerr_data['release_date'].split("-")[0]
                    title = themerr_data['title']
                    summary = themerr_data['overview']
                    database_link_src = `https://www.themoviedb.org/movie/${themerr_data['id']}`
                    edit_link = `https://github.com/${org_name}/${themerr_database}/issues/new?assignees=&labels=request-theme&template=theme.yml&title=${encodeURIComponent('[MOVIE]: ')}${encodeURIComponent(title)}&database_url=${encodeURIComponent(database_link_src)}`
                } else if (type === "movie_collections") {
                    title = themerr_data['name']
                    summary = themerr_data['overview']
                    database_link_src = `https://www.themoviedb.org/collection/${themerr_data['id']}`
                    edit_link = `https://github.com/${org_name}/${themerr_database}/issues/new?assignees=&labels=request-theme&template=theme.yml&title=${encodeURIComponent('[MOVIE COLLECTION]: ')}${encodeURIComponent(title)}&database_url=${encodeURIComponent(database_link_src)}`
                } else if (type === "tv_shows") {
                    year = themerr_data['first_air_date'].split("-")[0]
                    title = themerr_data['name']
                    summary = themerr_data['overview']
                    database_link_src = `https://www.themoviedb.org/tv/${themerr_data['id']}`
                    edit_link = `https://github.com/${org_name}/${themerr_database}/issues/new?assignees=&labels=request-theme&template=theme.yml&title=${encodeURIComponent('[TV SHOW]: ')}${encodeURIComponent(title)}&database_url=${encodeURIComponent(database_link_src)}`
                }

                // Replace any temporary title without replacing the focused card.
                item_container.replaceChildren()
                if (poster_src) {
                    const poster = document.createElement("img")
                    poster.className = "theme-poster"
                    poster.src = poster_src
                    poster.alt = ""
                    poster.loading = "lazy"
                    item_container.appendChild(poster)
                }

                const details = document.createElement("div")
                details.className = "theme-details"
                item_container.appendChild(details)

                const heading = document.createElement("h3")
                heading.textContent = year ? `${title} (${year})` : title
                details.appendChild(heading)

                if (summary) {
                    const description = document.createElement("p")
                    description.textContent = summary
                    details.appendChild(description)
                }

                const actions = document.createElement("div")
                actions.className = "theme-actions"
                details.appendChild(actions)

                const database = document.createElement("a")
                database.href = database_link_src
                database.target = "_blank"
                database.rel = "noopener"
                database.className = "btn provider-link"
                const movie_database = types_dict[type].database === "themoviedb"
                const logo = document.createElement("img")
                logo.alt = movie_database ? "TMDB" : "IGDB"
                logo.addEventListener("error", () => logo.replaceWith(logo.alt), {once: true})
                logo.src = base_path + (movie_database ? "/assets/img/tmdb.svg" : "/assets/img/igdb.jpg")
                database.appendChild(logo)
                database.setAttribute("aria-label", movie_database
                    ? "TMDB (The Movie Database)" : "IGDB (Internet Game Database)")
                actions.appendChild(database)

                const video = new URL(themerr_data.youtube_theme_url)
                const youtube_id = video.searchParams.get("v") || video.pathname.split("/").pop()
                const play = document.createElement("button")
                play.className = "btn btn-primary play-theme"
                play.type = "button"
                play.textContent = "Play theme"
                play.addEventListener("click", () => changeVideo(youtube_id, title, play))
                actions.appendChild(play)

                const edit = document.createElement("a")
                edit.className = "btn"
                edit.href = edit_link
                edit.target = "_blank"
                edit.rel = "noopener"
                edit.textContent = "Edit"
                actions.appendChild(edit)
            }
        })
    }
}


/**
 * Append a supported search form field to a FormData payload.
 *
 * @param {FormData} data Search form payload.
 * @param {HTMLInputElement|HTMLTextAreaElement|HTMLSelectElement} field Search form field.
 * @returns {void}
 */
let append_search_field = function (data, field) {
    if (field.type === "submit" || field.type === "button") {
        return
    }

    if (field.type === "checkbox") {
        data.append(field.id, field.checked)
        return
    }

    if (field.type === "radio") {
        if (field.checked) {
            data.append(field.id, field.value)
        }
        return
    }

    data.append(field.id, field.value)
}


/**
 * Collect search form values.
 *
 * @returns {FormData} Search form payload.
 */
let get_search_form_data = function () {
    let data = new FormData()
    let all = document.querySelectorAll("#searchForm input, #searchForm textarea, #searchForm select")
    for (let field of all) {
        append_search_field(data, field)
    }

    return data
}


/**
 * Match words across differences in case, accents, punctuation and whitespace.
 *
 * @param {string} text Query or title.
 * @returns {string} Text used for comparisons only.
 */
function normalize_title(text) {
    return text.normalize("NFKD").toLowerCase().replaceAll(/\p{M}/gu, "")
        .replaceAll(/[^\p{L}\p{N}]+/gu, " ").trim()
}


const search_indexes = new Map()


/**
 * Cache the in-flight request as well as its result, including an empty index.
 * A failed request must be retried on the next search.
 *
 * @param {string} type Database category key.
 * @returns {Promise<Object[]>} Titles with their normalized search text.
 */
function load_search_items(type) {
    if (!search_indexes.has(type)) {
        const url = get_trusted_json_url(`${base_path}/assets/search/${type}.json`)
        const index = globalThis.fetch(url).then(async response => {
            if (!response.ok) {
                throw new Error(`Failed to load title index: ${response.status}`)
            }
            const items = await response.json()
            return items.map(item => ({...item, normalized: normalize_title(item.title)}))
        }).catch(error => {
            search_indexes.delete(type)
            throw error
        })
        search_indexes.set(type, index)
    }
    return search_indexes.get(type)
}


/**
 * Rank literal matches above fuzzy scores (0–100), independent of the length of the full title.
 *
 * @param {string} title Normalized title.
 * @param {string} term Normalized query.
 * @returns {number} Match score.
 */
function search_score(title, term) {
    if (title === term) {
        return 103
    }
    if (` ${title} `.includes(` ${term} `)) {
        return 102
    }
    if (title.includes(term)) {
        return 101
    }
    // The length difference alone can put the best possible similarity below 40%.
    if (Math.min(title.length, term.length) < 0.4 * Math.max(title.length, term.length)) {
        return 0
    }
    return globalThis.levenshteinDistance(term, title)
}


/**
 * Yield between batches so a new search or a clear can interrupt a long scan.
 *
 * @param {Object[]} items Cached title index.
 * @param {string} term Normalized query.
 * @param {HTMLElement} results Current search's result container.
 * @returns {Promise<Object[]>} Ranked matches for this search only.
 */
async function get_search_results(items, term, results) {
    const matches = []
    for (let i = 0; i < items.length; i++) {
        if (i > 0 && i % 200 === 0) {
            await new Promise(resolve => setTimeout(resolve, 0))
            if (!results.isConnected) {
                return []
            }
        }
        const item = items[i]
        const score = search_score(item.normalized, term)
        if (score >= 40) {
            matches.push({...item, score})
        }
    }
    return matches.sort(globalThis.rankingSorter("score", "title"))
}


/**
 * Request details only for the visible batch, preserving the ranking as the cards load.
 *
 * @param {string} type Database category key.
 * @param {Object[]} matches Ranked titles.
 * @param {HTMLElement} results Container for this query.
 * @returns {void}
 */
function render_search_results(type, matches, results) {
    const cards = document.createElement("div")
    const more = document.createElement("button")
    more.type = "button"
    more.className = "btn btn-primary"
    more.textContent = "Load More"
    results.append(cards, more)

    let offset = 0

    // Only advance through the results when this button is used.
    function show_next_page() {
        const page = matches.slice(offset, offset + 10)
        populate_results(type, page, cards)
        if (document.activeElement === more) {
            const first_card = cards.children[offset]
            first_card.tabIndex = -1
            first_card.setAttribute("role", "group")
            first_card.setAttribute("aria-label", page[0].title)
            // Empty cards are hidden until their asynchronous detail request finishes.
            if (!first_card.hasChildNodes()) {
                first_card.textContent = page[0].title
            }
            first_card.focus()
        }
        offset += page.length
        if (offset === matches.length) {
            more.remove()
        }
    }
    more.addEventListener("click", show_next_page)
    show_next_page()
}


/**
 * Replace the previous search immediately. Detached searches cannot update the new results.
 *
 * @returns {Promise<void>}
 */
async function run_search() {
    const container = document.getElementById("search-container")
    const data = get_search_form_data()
    const type = data.get("search_type")
    const term = normalize_title(data.get("search_term"))
    container.replaceChildren()
    set_theme_type_picker_hidden(Boolean(term))
    set_content_sections_hidden(Boolean(term))
    if (!term) {
        return
    }

    const results = document.createElement("div")
    const status = document.createElement("p")
    status.setAttribute("role", "status")
    status.textContent = "Searching…"
    container.append(status, results)
    try {
        const items = await load_search_items(type)
        if (!results.isConnected) {
            return
        }
        const matches = await get_search_results(items, term, results)
        if (!results.isConnected) {
            return
        }
        if (!matches.length) {
            status.textContent = "No matching titles."
            return
        }
        status.textContent = `Matches: ${matches.length}`
        render_search_results(type, matches, results)
    } catch {
        status.textContent = "Could not load search results. Please try again."
    }
}

globalThis.run_search = run_search
globalThis.themerrItemLoader = {
    append_load_more_controls,
    append_search_field,
    content_section_ids,
    get_active_type,
    get_json_response,
    get_search_form_data,
    get_search_results,
    get_type_from_hash,
    get_type_section,
    initialize_theme_type_cards,
    initialize_type_loader,
    load_search_items,
    load_total_pages,
    normalize_theme_type,
    on_document_ready,
    populate_results,
    request_json,
    run_search,
    set_content_sections_hidden,
    set_theme_type_card_selected,
    set_theme_type_picker_hidden,
    show_theme_type,
    types_dict,
    get_trusted_json_url,
    trusted_json_path_prefix,
}

/**
 * Handle keyboard and button submissions using the same search renderer.
 *
 * @returns {void}
 */
on_document_ready(function() {
    initialize_theme_type_cards()

    document.getElementById("search_term").addEventListener("input", event => {
        if (!event.target.value) void run_search()
    })
    document.getElementById("search_type").addEventListener("change", function () {
        if (document.getElementById("search-container").childElementCount) {
            void run_search()
        }
    })
    document.getElementById("searchForm").addEventListener("submit", function (event) {
        event.preventDefault()
        void run_search()
    })
})
