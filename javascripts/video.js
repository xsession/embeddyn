// Video tutorials: chapter links (data-seek, seconds) jump the page's video there and play it.
document$.subscribe(() => {
  document.querySelectorAll(".video-chapters a[data-seek]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      const box = link.closest(".video-chapters");
      const video = document.getElementById(box.dataset.video);
      if (!video) return;
      video.currentTime = Number(link.dataset.seek);
      video.scrollIntoView({ behavior: "smooth", block: "center" });
      video.play();
    });
  });
});
