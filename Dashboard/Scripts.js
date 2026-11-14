
const API_BASE_URL = "http://192.168.40.131:8000";

// Fetch data from FastAPI
async function getData(endpoint) {
    const response = await fetch(`${API_BASE_URL}${endpoint}`);

    if (!response.ok) {
        throw new Error(`HTTP Error: ${response.status}`);
    }

    return await response.json();
}


// CPU Monitoring
async function loadCPU() {
    try {
        const data = await getData("/Cpu_Monitoring");

        document.getElementById("cpu-usage").textContent =
            data["The CPU Persent "];

        document.getElementById("cpu-cores").textContent =
            `${data["The coures Logical "]} | ${data["The Course Pysical "]}`;

    } catch (error) {
        console.error("CPU Error:", error);
        document.getElementById("cpu-usage").textContent = "Unavailable";
    }
}


// RAM Monitoring
async function loadRAM() {
    try {
        const data = await getData("/Ram_Monitoring");

        const used = parseFloat(data["The Ram in Used"]);
        const total = parseFloat(data["The Ram Total"]);

        const percentage = (used / total) * 100;

        document.getElementById("ram-usage").textContent =
            `${percentage.toFixed(1)}%`;

        document.getElementById("ram-details").textContent =
            `${data["The Ram in Used"]} / ${data["The Ram Total"]}`;

    } catch (error) {
        console.error("RAM Error:", error);
        document.getElementById("ram-usage").textContent = "Unavailable";
    }
}


// Disk Monitoring
async function loadDisk() {
    try {
        const data = await getData("/Disk_Monitoring");

        const used = parseFloat(data["The Disk Used "]);
        const total = parseFloat(data["The Disk Total "]);

        const percentage = (used / total) * 100;

        document.getElementById("disk-usage").textContent =
            `${percentage.toFixed(1)}%`;

        document.getElementById("disk-details").textContent =
            `${data["The Disk Used "]} / ${data["The Disk Total "]}`;

    } catch (error) {
        console.error("Disk Error:", error);
        document.getElementById("disk-usage").textContent = "Unavailable";
    }
}


// Load all resources
async function loadOverview() {
    await Promise.allSettled([
        loadCPU(),
        loadRAM(),
        loadDisk()
    ]);
}

loadOverview();
