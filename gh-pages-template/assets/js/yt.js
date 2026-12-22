/* global document */
/**
 * @file On-demand theme playback with YouTube's built-in transport controls.
 */
const themePlayer = document.getElementById("player-navbar")
const playerFrame = document.getElementById("youtube-player")
const playerLink = document.getElementById("player-link")
const playerTitle = document.getElementById("player-title")
const closePlayer = document.getElementById("close-player")
let playButton

/**
 * Replace the current video, keeping only one player active.
 *
 * @param {string} videoId YouTube video identifier.
 * @param {string} title Title of the selected theme.
 * @param {HTMLButtonElement} trigger Button that opened the player.
 * @returns {void}
 */
globalThis.changeVideo = function (videoId, title, trigger) {
    playButton = trigger
    const id = encodeURIComponent(videoId)
    playerLink.href = "https://www.youtube.com/watch?v=" + id
    playerTitle.textContent = title

    const frame = document.createElement("iframe")
    frame.src = "https://www.youtube.com/embed/" + id + "?autoplay=1&playsinline=1"
    frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen"
    frame.title = title + " theme"
    playerFrame.replaceChildren(frame)
    themePlayer.hidden = false
    closePlayer.focus({preventScroll: true})
}

closePlayer.addEventListener("click", function () {
    themePlayer.hidden = true
    playerFrame.replaceChildren()
    playButton.focus({preventScroll: true})
})
