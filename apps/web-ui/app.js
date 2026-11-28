const connectBtn = document.getElementById("connectBtn");
const disconnectBtn = document.getElementById("disconnectBtn");
const brokerUrlInput = document.getElementById("brokerUrl");
const topicPrefixInput = document.getElementById("topicPrefix");
const connectionStatus = document.getElementById("connectionStatus");
const consoleLog = document.getElementById("consoleLog");

const takeoffBtn = document.getElementById("takeoffBtn");
const landBtn = document.getElementById("landBtn");
const holdBtn = document.getElementById("holdBtn");
const gotoBtn = document.getElementById("gotoBtn");
const modeBtn = document.getElementById("modeBtn");

let client = null;
let prefix = "alterego";

const fields = {
  statusMode: document.getElementById("statusMode"),
  statusBattery: document.getElementById("statusBattery"),
  statusLink: document.getElementById("statusLink"),
  statusAir: document.getElementById("statusAir"),
  locLat: document.getElementById("locLat"),
  locLon: document.getElementById("locLon"),
  locAlt: document.getElementById("locAlt"),
  tempC: document.getElementById("tempC"),
  maintHours: document.getElementById("maintHours"),
  maintDue: document.getElementById("maintDue"),
  maintNext: document.getElementById("maintNext"),
  missionId: document.getElementById("missionId"),
  missionStep: document.getElementById("missionStep"),
  missionStatus: document.getElementById("missionStatus"),
};

function log(message) {
  const time = new Date().toLocaleTimeString();
  consoleLog.textContent = `[${time}] ${message}\n` + consoleLog.textContent;
}

function setStatus(text, online) {
  connectionStatus.textContent = text;
  connectionStatus.style.color = online ? "#7fd67f" : "#ff8a6b";
}

function updateVision(items) {
  const container = document.getElementById("visionItems");
  container.innerHTML = "";
  if (!items || items.length === 0) {
    container.innerHTML = "<span class='chip'>no objects</span>";
    return;
  }
  items.forEach((item) => {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = `${item.label} (${Math.round(item.confidence * 100)}%)`;
    container.appendChild(chip);
  });
}

function connect() {
  if (!window.mqtt) {
    log("MQTT client library not found. Check script loading.");
    return;
  }
  if (client && client.connected) {
    return;
  }
  const url = brokerUrlInput.value.trim();
  prefix = topicPrefixInput.value.trim() || "alterego";
  log(`Connecting to ${url}...`);
  client = window.mqtt.connect(url, {
    clientId: `alterego-web-${Math.random().toString(16).slice(2, 10)}`,
  });

  client.on("connect", () => {
    setStatus("online", true);
    log("Connected.");
    client.subscribe(`${prefix}/telemetry/#`);
  });

  client.on("close", () => {
    setStatus("offline", false);
    log("Disconnected.");
  });

  client.on("error", (err) => {
    setStatus("error", false);
    log(`Error: ${err.message || err}`);
  });

  client.on("message", (topic, payload) => {
    let data = {};
    try {
      data = JSON.parse(payload.toString());
    } catch (err) {
      log(`Bad payload on ${topic}`);
      return;
    }
    handleTelemetry(topic, data);
  });
}

function disconnect() {
  if (!client) {
    return;
  }
  client.end();
}

function publishCommand(suffix, payload) {
  if (!client || !client.connected) {
    log("Not connected to a broker.");
    return;
  }
  const topic = `${prefix}/command/${suffix}`;
  client.publish(topic, JSON.stringify(payload));
  log(`Published ${suffix}: ${JSON.stringify(payload)}`);
}

function handleTelemetry(topic, data) {
  if (topic.endsWith("telemetry/location")) {
    fields.locLat.textContent = data.lat?.toFixed(6) ?? "--";
    fields.locLon.textContent = data.lon?.toFixed(6) ?? "--";
    fields.locAlt.textContent = `${data.alt_m?.toFixed(1) ?? "--"} m`;
  } else if (topic.endsWith("telemetry/temperature")) {
    fields.tempC.textContent = `${data.c ?? "--"} C`;
  } else if (topic.endsWith("telemetry/maintenance")) {
    fields.maintHours.textContent = data.flight_hours ?? "--";
    fields.maintDue.textContent = data.due ? "yes" : "no";
    fields.maintNext.textContent = `${data.next_service_in_h ?? "--"} h`;
  } else if (topic.endsWith("telemetry/vision/objects")) {
    updateVision(data.items || []);
  } else if (topic.endsWith("telemetry/mission/summary")) {
    fields.missionId.textContent = data.mission_id ?? "--";
    fields.missionStep.textContent = `${data.step ?? "--"} / ${data.total_steps ?? "--"}`;
    fields.missionStatus.textContent = data.status ?? "--";
  } else if (topic.endsWith("telemetry/status")) {
    fields.statusMode.textContent = data.mode ?? "--";
    fields.statusBattery.textContent = `${data.battery_pct ?? "--"}%`;
    fields.statusLink.textContent = data.link ?? "--";
    fields.statusAir.textContent = data.in_air ? "true" : "false";
  }
}

connectBtn.addEventListener("click", connect);
disconnectBtn.addEventListener("click", disconnect);

takeoffBtn.addEventListener("click", () => publishCommand("takeoff", { arm: true }));
landBtn.addEventListener("click", () => publishCommand("land", { reason: "manual" }));

holdBtn.addEventListener("click", () => {
  const duration = Number(document.getElementById("holdDuration").value || 0);
  publishCommand("hold", { duration_s: duration });
});

gotoBtn.addEventListener("click", () => {
  const lat = Number(document.getElementById("gotoLat").value);
  const lon = Number(document.getElementById("gotoLon").value);
  const alt = Number(document.getElementById("gotoAlt").value || 0);
  publishCommand("goto", { lat, lon, alt_m: alt });
});

modeBtn.addEventListener("click", () => {
  const mode = document.getElementById("modeSelect").value;
  publishCommand("mode", { mode });
});
