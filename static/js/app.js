document.addEventListener("DOMContentLoaded", function () {
  // Confirm before destructive deletes
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var msg = form.getAttribute("data-confirm") || "Are you sure?";
      if (!window.confirm(msg)) {
        event.preventDefault();
      }
    });
  });

  // Auto-suggest warehouse temperature bounds when creating a shipment
  var warehouseSelect = document.getElementById("shipment-warehouse-select");
  if (warehouseSelect) {
    warehouseSelect.addEventListener("change", function () {
      var selected = warehouseSelect.options[warehouseSelect.selectedIndex];
      var minTemp = selected.getAttribute("data-min-temp");
      var maxTemp = selected.getAttribute("data-max-temp");
      var minInput = document.getElementById("shipment-min-temp");
      var maxInput = document.getElementById("shipment-max-temp");
      if (minTemp !== null && maxTemp !== null && minInput && maxInput) {
        if (!minInput.dataset.edited) {
          minInput.value = minTemp;
        }
        if (!maxInput.dataset.edited) {
          maxInput.value = maxTemp;
        }
      }
    });

    ["shipment-min-temp", "shipment-max-temp"].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", function () {
          el.dataset.edited = "1";
        });
      }
    });
  }

  // Dashboard Temperature Chart
  var dashCanvas = document.getElementById("dashboardTempChart");
  if (dashCanvas && typeof Chart !== "undefined") {
    var dashChart = null;
    var selectEl = document.getElementById("dashboard-chart-shipment");
    var simulateBtn = document.getElementById("dashboard-simulate-btn");
    var chartMeta = document.getElementById("dashboard-chart-meta");

    function loadDashboardChart(shipmentId) {
      var url = "/api/dashboard/temperature-chart";
      if (shipmentId) {
        url += "?shipment_id=" + encodeURIComponent(shipmentId);
      }
      fetch(url)
        .then(function (res) {
          if (!res.ok) throw new Error("HTTP " + res.status);
          return res.json();
        })
        .then(function (data) {
          if (data.error) return;
          if (chartMeta && data.mode === "single") {
            chartMeta.textContent =
              "Permitted range: " +
              data.min_temp.toFixed(1) +
              "°C to " +
              data.max_temp.toFixed(1) +
              "°C";
          }

          var labels = data.labels || [];
          var temps = data.temperatures || [];
          var minLine = labels.map(function () {
            return data.min_temp;
          });
          var maxLine = labels.map(function () {
            return data.max_temp;
          });

          if (dashChart) {
            dashChart.destroy();
          }

          dashChart = new Chart(dashCanvas.getContext("2d"), {
            type: "line",
            data: {
              labels: labels,
              datasets: [
                {
                  label: "Temperature (°C)",
                  data: temps,
                  borderColor: "#1b365d",
                  backgroundColor: "rgba(27, 54, 93, 0.08)",
                  borderWidth: 2,
                  pointRadius: 3.5,
                  fill: true,
                  tension: 0.2,
                },
                {
                  label: "Max Limit (°C)",
                  data: maxLine,
                  borderColor: "#b91c1c",
                  borderWidth: 1.5,
                  borderDash: [5, 4],
                  pointRadius: 0,
                  fill: false,
                },
                {
                  label: "Min Limit (°C)",
                  data: minLine,
                  borderColor: "#0f766e",
                  borderWidth: 1.5,
                  borderDash: [5, 4],
                  pointRadius: 0,
                  fill: false,
                },
              ],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: {
                legend: {
                  position: "bottom",
                  labels: { boxWidth: 12, font: { size: 12 } },
                },
              },
              scales: {
                y: {
                  title: { display: true, text: "Temperature (°C)" },
                  grid: { color: "#eef2f6" },
                },
                x: {
                  grid: { display: false },
                },
              },
            },
          });
        })
        .catch(function (err) {
          console.error("Dashboard chart error:", err);
        });
    }

    if (selectEl) {
      loadDashboardChart(selectEl.value);
      selectEl.addEventListener("change", function () {
        loadDashboardChart(selectEl.value);
      });
    }

    if (simulateBtn && selectEl) {
      simulateBtn.addEventListener("click", function () {
        var shipmentId = selectEl.value;
        if (!shipmentId) return;
        simulateBtn.disabled = true;
        fetch("/shipments/" + shipmentId + "/simulate", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
          },
          body: JSON.stringify({ mode: "auto" }),
        })
          .then(function (res) {
            return res.json();
          })
          .then(function (result) {
            if (result.ok) {
              window.location.href = "/?chart_shipment_id=" + encodeURIComponent(shipmentId);
            }
          })
          .finally(function () {
            simulateBtn.disabled = false;
          });
      });
    }
  }

  // Shipment Detail Condition History Chart
  var detailCanvas = document.getElementById("shipmentConditionChart");
  if (detailCanvas && typeof Chart !== "undefined") {
    var shipmentId = detailCanvas.getAttribute("data-shipment-id");
    fetch("/api/shipments/" + shipmentId + "/readings")
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
        if (data.error) return;
        var labels = data.labels || [];
        var maxTempLine = labels.map(function () {
          return data.max_temp;
        });
        var minTempLine = labels.map(function () {
          return data.min_temp;
        });

        new Chart(detailCanvas.getContext("2d"), {
          type: "line",
          data: {
            labels: labels,
            datasets: [
              {
                label: "Temperature (°C)",
                data: data.temperatures,
                borderColor: "#1b365d",
                backgroundColor: "rgba(27, 54, 93, 0.08)",
                borderWidth: 2,
                pointRadius: 3.5,
                yAxisID: "y",
                tension: 0.2,
              },
              {
                label: "Humidity (%)",
                data: data.humidities,
                borderColor: "#475569",
                backgroundColor: "transparent",
                borderWidth: 2,
                pointRadius: 3,
                yAxisID: "y1",
                tension: 0.2,
              },
              {
                label: "Max Temp Limit (°C)",
                data: maxTempLine,
                borderColor: "#b91c1c",
                borderWidth: 1.5,
                borderDash: [5, 4],
                pointRadius: 0,
                yAxisID: "y",
              },
              {
                label: "Min Temp Limit (°C)",
                data: minTempLine,
                borderColor: "#0f766e",
                borderWidth: 1.5,
                borderDash: [5, 4],
                pointRadius: 0,
                yAxisID: "y",
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: {
                position: "bottom",
                labels: { boxWidth: 12, font: { size: 12 } },
              },
            },
            scales: {
              y: {
                type: "linear",
                position: "left",
                title: { display: true, text: "Temperature (°C)" },
                grid: { color: "#eef2f6" },
              },
              y1: {
                type: "linear",
                position: "right",
                min: 0,
                max: 100,
                title: { display: true, text: "Humidity (%)" },
                grid: { drawOnChartArea: false },
              },
              x: {
                grid: { display: false },
              },
            },
          },
        });
      })
      .catch(function (err) {
        console.error("Shipment condition chart error:", err);
      });
  }
});

