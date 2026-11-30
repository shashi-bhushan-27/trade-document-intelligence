import { useEffect, useState } from "react";
import {
  Home,
  Upload,
  ClipboardList,
  Settings,
  FileText,
  Receipt,
  Truck,
  Scale,
  Camera,
  FolderOpen,
  ArrowLeft,
  X,
} from "lucide-react";

const DOCUMENT_TYPES = [
  { type: "invoice", label: "Invoice", icon: Receipt },
  { type: "eway_bill", label: "E-way Bill", icon: Truck },
  { type: "grn", label: "Goods Receipt Note", icon: FileText },
  { type: "weighbridge", label: "Weighbridge", icon: Scale },
];

export default function MobileNavigation({
  activeTab,
  setActiveTab,
  onUpload,
  uploading = false,
  sourcePickerRequest = null,
}) {
  const [uploadOpen, setUploadOpen] = useState(false);
  const [selectedType, setSelectedType] = useState(null);

  useEffect(() => {
    if (!sourcePickerRequest?.documentType) {
      return;
    }

    setSelectedType(sourcePickerRequest.documentType);
    setUploadOpen(true);
  }, [sourcePickerRequest]);

  function closeUpload() {
    setUploadOpen(false);
    setSelectedType(null);
  }

  function chooseDocument(type) {
    setSelectedType(type);
  }

  function chooseSource(source) {
    const type = selectedType;

    closeUpload();

    if (type) {
      onUpload(type, source);
    }
  }

  const selectedDocument = DOCUMENT_TYPES.find(
    (item) => item.type === selectedType
  );

  return (
    <>
      {uploadOpen && (
        <div
          className="mobile-upload-backdrop"
          onClick={closeUpload}
        >
          <section
            className="mobile-upload-sheet"
            role="dialog"
            aria-modal="true"
            aria-labelledby="mobile-upload-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="mobile-sheet-heading">

              {selectedType && (
                <button
                  type="button"
                  className="mobile-sheet-back"
                  onClick={() => setSelectedType(null)}
                  aria-label="Back to document types"
                >
                  <ArrowLeft size={19} />
                </button>
              )}

              <div className="mobile-sheet-title">
                <h2 id="mobile-upload-title">
                  {selectedType
                    ? "Choose how to upload"
                    : "Upload document"}
                </h2>

                <p>
                  {selectedType
                    ? `Add your ${selectedDocument?.label || "document"} using your camera or device.`
                    : "First select the type of trade document."}
                </p>
              </div>

              <button
                type="button"
                className="mobile-sheet-close"
                onClick={closeUpload}
                aria-label="Close upload menu"
              >
                <X size={20} />
              </button>
            </div>

            {!selectedType ? (
              <div className="mobile-upload-options">
                {DOCUMENT_TYPES.map((item) => {
                  const Icon = item.icon;

                  return (
                    <button
                      type="button"
                      key={item.type}
                      className="mobile-upload-option"
                      onClick={() => chooseDocument(item.type)}
                    >
                      <span className="mobile-upload-option-icon">
                        <Icon size={21} />
                      </span>

                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="mobile-upload-options">

                <button
                  type="button"
                  className="mobile-upload-option"
                  onClick={() => chooseSource("camera")}
                >
                  <span className="mobile-upload-option-icon">
                    <Camera size={23} />
                  </span>

                  <span>Take Photo</span>
                  <small>Use your phone camera</small>
                </button>

                <button
                  type="button"
                  className="mobile-upload-option"
                  onClick={() => chooseSource("files")}
                >
                  <span className="mobile-upload-option-icon">
                    <FolderOpen size={23} />
                  </span>

                  <span>Choose File</span>
                  <small>PDF or image from device</small>
                </button>

              </div>
            )}

            <p className="mobile-sheet-note">
              {selectedType
                ? "Supported formats: PDF, JPG, JPEG and PNG."
                : "Choose which trade document you want to upload."}
            </p>
          </section>
        </div>
      )}

      <nav
        className="mobile-bottom-nav"
        aria-label="Mobile navigation"
      >
        <button
          type="button"
          className={
            activeTab === "dashboard"
              ? "mobile-nav-btn active"
              : "mobile-nav-btn"
          }
          onClick={() => setActiveTab("dashboard")}
        >
          <Home size={21} />
          <span>Home</span>
        </button>

        <button
          type="button"
          className="mobile-nav-btn mobile-nav-upload"
          disabled={uploading}
          onClick={() => {
            setSelectedType(null);
            setUploadOpen(true);
          }}
        >
          <Upload size={21} />
          <span>Upload</span>
        </button>

        <button
          type="button"
          className={
            activeTab === "review"
              ? "mobile-nav-btn active"
              : "mobile-nav-btn"
          }
          onClick={() => setActiveTab("review")}
        >
          <ClipboardList size={21} />
          <span>Review</span>
        </button>

        <button
          type="button"
          className={
            activeTab === "settings"
              ? "mobile-nav-btn active"
              : "mobile-nav-btn"
          }
          onClick={() => setActiveTab("settings")}
        >
          <Settings size={21} />
          <span>Settings</span>
        </button>
      </nav>
    </>
  );
}