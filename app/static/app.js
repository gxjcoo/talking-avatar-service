async function refreshJobs() {
  const body = document.querySelector("#jobsBody");
  if (!body) return;
  const response = await fetch("/api/jobs");
  const jobs = await response.json();
  body.innerHTML = jobs.map((job) => {
    const action = job.status === "completed"
      ? `<a class="small-btn" href="/api/jobs/${job.id}/download">下载</a>`
      : `<a class="small-btn" href="/jobs/${job.id}">详情</a>`;
    return `
      <tr>
        <td><a href="/jobs/${job.id}">${escapeHtml(job.title)}</a></td>
        <td><span class="badge ${job.status}">${job.status}</span></td>
        <td>
          <div class="progress"><span style="width: ${job.progress}%"></span></div>
          ${job.progress}%
        </td>
        <td>${job.mode}</td>
        <td>${job.motion_template || "未选择"}</td>
        <td>${job.aspect_ratio} · ${job.width}x${job.height}</td>
        <td>${action}</td>
      </tr>`;
  }).join("");

  const queue = await fetch("/api/queue").then((result) => result.json());
  setText("queued", queue.queued);
  setText("running", queue.running);
  setText("completed", queue.completed);
  setText("failed", queue.failed);
}

function setText(id, value) {
  const element = document.getElementById(id);
  if (element) element.textContent = value;
}

function formatSeconds(value) {
  return value === null || value === undefined ? "识别中" : `${Number(value).toFixed(1)} 秒`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

const createForm = document.querySelector("#createForm");
if (createForm) {
  createForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = document.querySelector("#formStatus");
    status.textContent = "正在上传并创建任务...";
    const response = await fetch("/api/jobs", {
      method: "POST",
      body: new FormData(createForm),
    });
    if (!response.ok) {
      const payload = await response.json();
      status.textContent = payload.detail || "创建失败";
      return;
    }
    const job = await response.json();
    status.textContent = "任务已创建，正在进入队列。";
    window.location.href = `/jobs/${job.id}`;
  });
}

function updateAvatarPreview() {
  const select = document.querySelector("#avatarSelect");
  const preview = document.querySelector("#avatarPreview");
  if (!select || !preview) return;
  const option = select.selectedOptions[0];
  const previewUrl = option?.dataset.preview;
  if (!previewUrl) {
    preview.removeAttribute("src");
    preview.classList.add("hidden");
    return;
  }
  preview.src = previewUrl;
  preview.classList.remove("hidden");
  preview.load();
}

const avatarSelect = document.querySelector("#avatarSelect");
if (avatarSelect) {
  avatarSelect.addEventListener("change", updateAvatarPreview);
  updateAvatarPreview();
}

document.querySelectorAll("[data-action]").forEach((button) => {
  button.addEventListener("click", async () => {
    const action = button.dataset.action;
    const jobId = button.dataset.job;
    await fetch(`/api/jobs/${jobId}/${action}`, { method: "POST" });
    window.location.reload();
  });
});

if (document.querySelector("#jobsBody")) {
  setInterval(refreshJobs, 3000);
}

async function refreshJobDetail() {
  const detail = document.querySelector("#jobDetail");
  if (!detail) return;
  const response = await fetch(`/api/jobs/${detail.dataset.jobId}`);
  if (!response.ok) return;
  const job = await response.json();

  setText("jobTitle", job.title);
  setText("jobProgressText", `${job.progress}%`);
  setText("jobAudioSeconds", formatSeconds(job.audio_seconds));
  setText("jobMessage", job.message);

  const status = document.querySelector("#jobStatus");
  if (status) {
    status.textContent = job.status;
    status.className = `badge ${job.status}`;
  }

  const progressBar = document.querySelector("#jobProgressBar");
  if (progressBar) progressBar.style.width = `${job.progress}%`;

  const error = document.querySelector("#jobError");
  if (error) {
    error.textContent = job.error || "";
    error.classList.toggle("hidden", !job.error);
  }

  const downloadLink = document.querySelector("#downloadLink");
  if (downloadLink) {
    downloadLink.classList.toggle("hidden", job.status !== "completed");
  }

  const events = document.querySelector("#jobEvents");
  if (events && Array.isArray(job.events)) {
    events.innerHTML = job.events.map((event) => (
      `<li><span>${escapeHtml(event.created_at)}</span><strong>${escapeHtml(event.level)}</strong>${escapeHtml(event.message)}</li>`
    )).join("");
  }
}

if (document.querySelector("#jobDetail")) {
  refreshJobDetail();
  setInterval(refreshJobDetail, 3000);
}
