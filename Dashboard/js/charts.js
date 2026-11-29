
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
                backgroundColor: color + "20",
                borderWidth: 3,
                fill: true,
                tension: 0.4,
                pointRadius: 3,
                pointHoverRadius: 7,
                pointBackgroundColor: color,
                pointBorderColor: "#ffffff",
                pointBorderWidth: 1.5,
                pointHoverBackgroundColor: "#ffffff",
                pointHoverBorderColor: color,
                pointHoverBorderWidth: 3
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: {
                intersect: false,
                mode: "index"
            },
            plugins: {
                legend: {
                    labels: {
                        color: "#f4d9ff",
                        usePointStyle: true,
                        pointStyle: "circle",
                        padding: 20,
                        font: {
                            family: "Arial",
                            size: 12
                        }
                    }
                },
                tooltip: {
                    backgroundColor: "rgba(15, 7, 27, 0.95)",
                    titleColor: "#ff72c6",
                    bodyColor: "#f5eaff",
                    borderColor: color,
                    borderWidth: 1,
                    padding: 12,
                    displayColors: true
                }
            },
            scales: {
                x: {
                    ticks: {
                        color: "#bda6d2"
                    },
                    grid: {
                        color: "rgba(180, 90, 255, 0.10)"
                    },
                    border: {
                        color: "rgba(220, 100, 255, 0.3)"
                    }
                },
                y: {
                    beginAtZero: true,
                    ticks: {
                        color: "#bda6d2",
                        callback: value => value + "%"
                    },
                    grid: {
                        color: "rgba(180, 90, 255, 0.13)"
                    },
                    border: {
                        color: "rgba(220, 100, 255, 0.3)"
                    }
                }
            }
        }
    });
}

export function initializeHistoryCharts() {
    createHistoryChart("cpu-history-chart", "CPU Usage (%)", "#ff3fa4");
    createHistoryChart("ram-history-chart", "RAM Usage (%)", "#b45cff");
    createHistoryChart("disk-history-chart", "Disk Usage (%)", "#ff79d1");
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
