import ItemSuggestionInput from "./ItemSuggestionInput";
import OcrRead from "./OcrRead";

import { LINE_ITEM_COLUMNS } from "../utils/review";

const PLAIN_COLUMNS = LINE_ITEM_COLUMNS.filter(
  (column) => column.key !== "description"
);


export default function LineItems({
  items = [],
  onItemChange,
}) {
  return (
    <section className="panel">

      <div className="section-title">
        Items
      </div>

      <div className="section-description">
        Every row of the document's item table. If an item name was
        misread, pick the right item from the list under it — its HSN
        code is filled in for you. Every cell can be edited.
      </div>

      <div className="table-wrapper line-items-table-wrapper">
        <table className="fields-table line-items-table">

          <thead>
            <tr>
              <th>#</th>
              {LINE_ITEM_COLUMNS.map((column) => (
                <th key={column.key}>{column.label}</th>
              ))}
            </tr>
          </thead>

          <tbody>
            {items.length === 0 ? (
              <tr>
                <td colSpan={LINE_ITEM_COLUMNS.length + 1} className="empty-table">
                  No item rows were found on this document.
                </td>
              </tr>
            ) : (
              items.map((item) => (
                <tr key={item.position}>

                  <td className="line-item-number" data-label="Item">
                    {item.position + 1}
                  </td>

                  <td data-label="Description"><ItemSuggestionInput
                      value={item.cells.description}
                      hsnCode={item.cells.hsn_code}
                      label={`Item ${item.position + 1} description`}
                      onChange={(value) =>
                        onItemChange(item.position, { description: value })
                      }
                      onHsnChange={(value) =>
                        onItemChange(item.position, { hsn_code: value })
                      }
                    />

                    <OcrRead ocrRead={item.ocrRead} compact />
                  </td>

                  {PLAIN_COLUMNS.map((column) => (
                    <td key={column.key} data-label={column.label}>
                      <input
                        className="field-input compact"
                        value={item.cells[column.key]}
                        aria-label={`Item ${item.position + 1} ${column.label}`}
                        onChange={(event) =>
                          onItemChange(item.position, { [column.key]: event.target.value })
                        }
                      />
                    </td>
                  ))}

                </tr>
              ))
            )}
          </tbody>

        </table>
      </div>

    </section>
  );
}
