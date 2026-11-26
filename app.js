"use strict";

const launch = document.querySelector("#launch");
const launchStatus = document.querySelector("#launch-status");
const local = location.protocol === "http:" && ["127.0.0.1", "localhost"].includes(location.hostname);

launch.hidden = !local;
document.querySelector("#public-access").hidden = local;

launch.addEventListener("click", async () => {
  launch.disabled = true;
  launchStatus.textContent = "正在打开本机启动窗口…";
  try {
    const response = await fetch("/api/launch/joint", {
      method: "POST",
      headers: { "X-Teleop-Launch": "1" },
    });
    const result = await response.json();
    launchStatus.textContent = result.message;
  } catch {
    launchStatus.textContent = "无法连接 Windows 本机启动服务，请检查 server.py 是否在运行。";
  } finally {
    launch.disabled = false;
  }
});
