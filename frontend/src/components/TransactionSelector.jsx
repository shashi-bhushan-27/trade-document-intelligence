export default function TransactionSelector({
  transactions = [],
  selectedId,
  setSelectedId,
  mismatchCount = 0,
}) {
  return (
    <div className="transaction-bar">

      <select
        value={selectedId}
        onChange={(event) =>
          setSelectedId(
            event.target.value
          )
        }
      >

        {transactions.map(
          (transaction) => (
            <option
              key={transaction.id}
              value={transaction.id}
            >
              {transaction.label}
            </option>
          )
        )}

      </select>

      <span className="mismatch-count">
        {mismatchCount} mismatches
      </span>

    </div>
  );
}