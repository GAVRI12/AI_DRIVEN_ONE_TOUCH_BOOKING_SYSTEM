import React, { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { API_BASE, SESSION_ID } from "../hooks/useChatbot.js";


// ✅ Weather code → emoji map
const weatherIcons = {
  0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️",
  45: "🌫️", 48: "🌫️",
  51: "🌦️", 53: "🌧️", 55: "🌧️",
  56: "🌧️❄️", 57: "🌧️❄️",
  61: "🌦️", 63: "🌧️", 65: "🌧️🌧️",
  66: "🌧️❄️", 67: "🌧️❄️",
  71: "🌨️", 73: "❄️", 75: "❄️❄️", 77: "🌨️",
  80: "🌦️", 81: "🌧️", 82: "⛈️",
  85: "🌨️", 86: "❄️❄️",
  95: "⛈️", 96: "⛈️❄️", 99: "⛈️❄️",
};

/** ---- helpers ---- */
function safeParse(jsonLike) {
  try {
    return typeof jsonLike === "string" ? JSON.parse(jsonLike) : jsonLike || {};
  } catch {
    return {};
  }
}
function hostname(url = "") {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/* Small heading with subtle underline */
function SectionHeader({ title, sub }) {
  return (
    <div className="section-head">
      <h2>{title}</h2>
      {sub ? <p className="section-sub">{sub}</p> : null}
    </div>
  );
}

/* Trip summary (hero card) from destination request */
function TripSummary({ req }) {
  if (!req) return null;
  const d = req;
  const destination = Array.isArray(d.destinations) ? d.destinations[0] : (d.destinations || "—");
  const depart      = Array.isArray(d.departure_city) ? d.departure_city[0] : (d.departure_city || "—");
  const start       = Array.isArray(d.start_date) ? d.start_date[0] : (d.start_date || "—");
  const end         = Array.isArray(d.end_date) ? d.end_date[0] : (d.end_date || "—");
  const days        = Array.isArray(d.duration_days) ? d.duration_days[0] : (d.duration_days ?? "—");
  const budgetVal   = Array.isArray(d.budget) ? d.budget[0] : d.budget;
  const budget      = budgetVal ? `₹${String(budgetVal)}` : "—";
  const pax         = Array.isArray(d.travelers) ? d.travelers[0] : (d.travelers ?? "—");
  const stay        = Array.isArray(d.accommodation) ? d.accommodation[0] : (d.accommodation || "—");
  const ride        = Array.isArray(d.transport) ? d.transport[0] : (d.transport || "—");
  const pace        = Array.isArray(d.pace) ? d.pace[0] : (d.pace || "—");
  const interests   = Array.isArray(d.interests) ? d.interests : [];

  return (
    <div className="panel hero">
      <div className="hero-left">
        <div className="pill">{destination} Trip</div>
        <h1 className="hero-title">Destination: {destination}</h1>
        <p className="hero-sub">From {depart}</p>
        <div className="hero-meta">
          <div><strong>Dates:</strong> {start} → {end} ({days} days)</div>
          <div><strong>Travelers:</strong> {pax}</div>
          <div><strong>Budget:</strong> {budget}</div>
          <div><strong>Stay:</strong> {stay}</div>
          <div><strong>Transport:</strong> {ride}</div>
          <div><strong>Pace:</strong> {pace}</div>
        </div>
        {interests.length > 0 && (
          <div className="chips">
            {interests.map((t) => (
              <span key={t} className="chip">{t}</span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function ImageGallery({ images = [], url, title }) {
  const imgs = Array.isArray(images) ? images.filter(Boolean) : [];
  const count = imgs.length;
  if (count === 0) return null;

  const first4 = imgs.slice(0, 4);
  const extra = count - 4;

  const Tile = ({ src, alt, className = "", showOverlay = false }) => (
    <a className={`tile ${className}`} href={url} target="_blank" rel="noreferrer">
      <img src={src} alt={alt} loading="lazy" />
      {showOverlay && extra > 0 && <div className="more-overlay">+{extra}</div>}
    </a>
  );

  if (count === 1) {
    return (
      <div className="gallery gallery-1">
        <Tile src={imgs[0]} alt={title} className="one" />
      </div>
    );
  }

  if (count === 2) {
    return (
      <div className="gallery gallery-2">
        <Tile src={imgs[0]} alt={title} className="two a" />
        <Tile src={imgs[1]} alt={title} className="two b" />
      </div>
    );
  }

  if (count === 3) {
    return (
      <div className="gallery gallery-3">
        <Tile src={imgs[0]} alt={title} className="three big" />
        <Tile src={imgs[1]} alt={title} className="three c" />
        <Tile src={imgs[2]} alt={title} className="three d" />
      </div>
    );
  }

  // 4 or more: 2x2 grid + overlay on the last tile if extra
  return (
    <div className="gallery gallery-4">
      {first4.map((src, i) => (
        <Tile
          key={src + i}
          src={src}
          alt={title}
          className={`four f${i + 1}`}
          showOverlay={i === 3 && extra > 0}
        />
      ))}
    </div>
  );
}

export default function BlankPage() {
  const location = useLocation();
  const [stateData, setStateData] = useState(() => location.state?.stateData || null);
  const [loading, setLoading] = useState(!stateData);
  const [error, setError] = useState("");

  // Fallback: if state was not passed via navigate, fetch it here
  useEffect(() => {
    if (stateData) return;
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(
          `${API_BASE}/chat/state?session_id=${encodeURIComponent(SESSION_ID)}`
        );
        const data = await res.json();
        if (!cancelled) setStateData(data);
      } catch (e) {
        if (!cancelled) setError("Failed to load AI Itineraries.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [stateData]);

  const trip = safeParse(stateData?.trip) || {};
  const dest = safeParse(stateData?.destination_agent);
  const weather = safeParse(stateData?.weather_forecast_agent);

  const destItems = Array.isArray(dest?.response) ? dest.response : [];
  const firstWeather = Array.isArray(weather?.response) ? weather.response[0] : null;
  const daily = Array.isArray(firstWeather?.daily_forecast) ? firstWeather.daily_forecast : [];
  const locationName = firstWeather?.location?.resolved_name || "—";

  const destinationName = Array.isArray(trip?.destinations)
    ? trip.destinations[0]
    : (trip?.destinations || "Destination");

  return (
    <div className="blog">
      <header className="blog-header">
        <h1 className="blog-title">AI Itineraries</h1>
        <p className="blog-sub">Curated picks for {destinationName} • Weather overview</p>
      </header>

      {loading && <div className="panel">Loading itinerary…</div>}
      {error && !loading && <div className="panel error">{error}</div>}

      {/* 70% / 20% split; remaining space acts as breathing room */}
      <div className="blog-grid">
        {/* 70% — Destination Agent side */}
        <section className="left-rail" aria-label="Destination insights">
          <TripSummary req={trip} />
          <SectionHeader
            title="Top Reads"
            sub={Array.isArray(trip?.interests) ? trip.interests.join(" • ") : "Recommendations"}
          />
          <div className="panel stream">
            {destItems.map((item, idx) => {
              const title =
                item.title && item.title !== "No title found"
                  ? item.title
                  : hostname(item.url) || "Untitled";
              return (
                <article key={idx} className="article-card">
                  <ImageGallery images={item.images} url={item.url} title={title} />
                  <div className="article-content">
                    <a className="article-title" href={item.url} target="_blank" rel="noreferrer">
                      {title}
                    </a>
                    <div className="article-meta">
                      <span className="dot" aria-hidden>•</span>
                      <span className="source">{hostname(item.url) || item.website}</span>
                    </div>
                    {item.snippet && <p className="snippet">{item.snippet}</p>}
                  </div>
                </article>
              );
            })}

            {destItems.length === 0 && (
              <div className="empty">No destination results available.</div>
            )}
          </div>
        </section>

        {/* 20% — AI Weather Agent info */}
        <aside className="panel weather-panel sticky" aria-label="Weather forecast">
          <div className="weather-head">
            <div className="weather-title">Weather • {locationName}</div>
          </div>

          <ul className="weather-list">
            {daily.slice(0, 7).map((d) => (
              <li key={d.date} className="weather-row">
                <wx-icon>{weatherIcons[d.weather_code] || "❔"}</wx-icon>
                <div className="wx-date">{new Date(d.date).toLocaleDateString()}</div>
                <div className="wx-desc">{d.weather_description}</div>
                <div className="wx-temps">
                  <span className="tmax">{Math.round(d.temperature_2m_max)}°</span>
                  <span className="tsep">/</span>
                  <span className="tmin">{Math.round(d.temperature_2m_min)}°</span>
                </div>
              </li>
            ))}
          </ul>

          {(!daily || daily.length === 0) && (
            <div className="empty small">Weather forecast unavailable.</div>
          )}
        </aside>
      </div>
    </div>
  );
}
