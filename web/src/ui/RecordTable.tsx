import { Link } from 'react-router'

type RecordRow = { id: string; cells: [string, string, string] }

export function RecordTable({ title, path, columns, rows }: {
  title: string; path: string; columns: [string, string, string, string]; rows: RecordRow[]
}) {
  return <table className="records" aria-label={title}>
    <thead><tr>{columns.map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}>
      <th scope="row"><Link to={path + '/' + row.id}>{row.id}</Link></th>
      {row.cells.map((value, index) => <td key={columns[index + 1]}>
        <span aria-hidden="true">{columns[index + 1]}</span>{value}
      </td>)}
    </tr>)}</tbody>
  </table>
}
