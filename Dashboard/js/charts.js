
const charts = {};

function createHistoryChart(canvasId, label, color) {
    const canvas = document.getElementById(canvasId);

    if (!canvas) {
        console.error(`Canvas not found: ${canvasId}`);
        return;
    }

    if (charts[canvasId]) {
        charts[canvasId].destroy();
    }

    charts[canvasId] = new Chart(canvas, {
        type: "line",
        data: {
            labels: [],
            datasets: [{
                label: label,
                data: [],
                borderColor: color,
                backgroundColor: color + "22",
                borderWidth: 2,
                fill: true,
                tension: 0.35,
                pointRadius: 2
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            plugins: {
                legend: {
                    labels: {
                        color: "#cbd5e1"
                    }
                }
            },
            scales: {
                x: {
                    ticks: { color: "#94a3b8" },
                    grid: { color: "#263244" }
                },
                y: {
                    beginAtZero: true,
                    ticks: { color: "#94a3b8" },
                    grid: { color: "#263244" }
                }
            }
        }
    });
}

export function initializeHistoryCharts() {
    createHistoryChart("cpu-history-chart", "CPU Usage (%)", "#38bdf8");
    createHistoryChart("ram-history-chart", "RAM Usage (%)", "#a78bfa");
    createHistoryChart("disk-history-chart", "Disk Usage (%)", "#34d399");
}

function updateHistoryChart(canvasId, records, valueCalculator, label) {
    const chart = charts[canvasId];

    if (!chart) return;

    chart.data.labels = records.map(record =>
        new Date(record.date).toLocaleTimeString()
    );

    chart.data.datasets[0].data = records.map(valueCalculator);
    chart.data.datasets[0].label = label;

    chart.update();
}

export function updateCPUHistory(records) {
    updateHistoryChart(
        "cpu-history-chart",
        records,
        record => record.cpu_percent,
        "CPU Usage (%)"
    );
}

export function updateRAMHistory(records) {
    updateHistoryChart(
        "ram-history-chart",
        records,
        record => record.ram_total > 0
            ? (record.ram_used / record.ram_total) * 100
            : 0,
        "RAM Usage (%)"
    );
}

export function updateDiskHistory(records) {
    updateHistoryChart(
        "disk-history-chart",
        records,
        record => record.disk_total > 0
            ? (record.disk_used / record.disk_total) * 100
            : 0,
        "Disk Usage (%)"
    );
}
