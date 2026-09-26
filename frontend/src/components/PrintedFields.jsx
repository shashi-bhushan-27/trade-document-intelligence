import OcrRead from "./OcrRead";

/*
  Consecutive fields under the same heading, in document order - the
  document's own layout, not a fixed schema.
*/
function groupBySection(fields) {
  const groups = [];

  fields.forEach((field) => {
    const last = groups[groups.length - 1];

    if (last && last.name === field.section) {
      last.fields.push(field);
    } else {
      groups.push({ name: field.section, fields: [field] });
    }
  });

  return groups;
}


export default function PrintedFields({
  fields = [],
  onFieldChange,
}) {
  const sections = groupBySection(fields);

  return (
    <section className="panel">

      <div className="section-title">
        Everything on this document
      </div>

      <div className="section-description">
        Every label and value printed on the document, under its own
        headings and in its own wording, top to bottom. Every value can
        be edited.
      </div>

      {fields.length === 0 ? (
        <div className="no-review">
          No other printed fields were extracted from this document.
        </div>
      ) : (
        sections.map((section, sectionIndex) => (
          <div
            className="printed-section"
            key={`${section.name ?? ""}-${sectionIndex}`}
          >

            {section.name && (
              <h3 className="printed-section-title">
                {section.name}
              </h3>
            )}

            <div className="table-wrapper">
              <table className="fields-table printed-table">

                <thead>
                  <tr>
                    <th>Label</th>
                    <th>Value</th>
                    <th>OCR read</th>
                  </tr>
                </thead>

                <tbody>
                  {section.fields.map((field) => (
                    <tr key={field.key}>

                      <td className="printed-label">
                        {field.label}
                      </td>

                      <td>
                        <input
                          className="field-input"
                          value={field.value}
                          aria-label={field.label}
                          onChange={(event) =>
                            onFieldChange(field.key, event.target.value)
                          }
                        />
                      </td>

                      <td>
                        <OcrRead ocrRead={field.ocrRead} />
                      </td>

                    </tr>
                  ))}
                </tbody>

              </table>
            </div>

          </div>
        ))
      )}

    </section>
  );
}
