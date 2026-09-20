import {
  Home,
  Upload,
  ClipboardList,
  Settings,
} from "lucide-react";

export default function Header({
  activeTab,
  setActiveTab,
  onUpload,
  uploading = false,
}) {
  function goHome() {
    setActiveTab("dashboard");
  }

  return (
    <header className="topbar">

      {/* LEFT SIDE - BRAND */}

      <div className="brand">

        <div className="brand-mark">
          TD
        </div>

        <div className="brand-text">

          <div className="brand-title">
            Trade Doc Intelligence
          </div>

          <div className="brand-subtitle">
            Checker dashboard
          </div>

        </div>

      </div>


      {/* RIGHT SIDE - NAVIGATION */}

      <nav className="topnav">

        {/* HOME */}

        <button
          type="button"
          className={
            activeTab === "dashboard"
              ? "nav-btn active"
              : "nav-btn"
          }
          onClick={goHome}
        >
          <Home size={16} />
          Home
        </button>


        {/* UPLOAD */}

        <button
          type="button"
          className="nav-btn"
          onClick={onUpload}
          disabled={uploading}
        >
          <Upload size={16} />

          {uploading
            ? "Uploading..."
            : "Upload"}
        </button>


        {/* REVIEW QUEUE */}

        <button
          type="button"
          className={
            activeTab === "review"
              ? "nav-btn active"
              : "nav-btn"
          }
          onClick={() =>
            setActiveTab("review")
          }
        >
          <ClipboardList size={16} />
          Review queue
        </button>


        {/* SETTINGS */}

        <button
          type="button"
          className={
            activeTab === "settings"
              ? "nav-btn active"
              : "nav-btn"
          }
          onClick={() =>
            setActiveTab("settings")
          }
        >
          <Settings size={16} />
          Settings
        </button>

      </nav>

    </header>
  );
}