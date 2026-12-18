
import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'

interface CategorySpending {
  category: string
  amount: number
}

interface CategoryDonutChartProps {
  data: CategorySpending[]
  total: number
}


const categoryColors: Record<string, string> = {
  'Food & Drinks': '#168c83',
  Education: '#8b7bc8',
  Health: '#e47791',
  'Home & Bills': '#f29a62',
  Transport: '#8ba65b',
  Other: '#d66b9b',
}


function CategoryDonutChart({
  data,
  total,
}: CategoryDonutChartProps) {
  return (
    <div className="category-donut-wrapper">
      <div className="category-donut-chart">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="amount"
              nameKey="category"
              cx="50%"
              cy="50%"
              innerRadius="58%"
              outerRadius="82%"
              paddingAngle={2}
              stroke="none"
            >
              {data.map((item) => (
                <Cell
                  key={item.category}
                  fill={categoryColors[item.category] ?? '#9ca3af'}
                />
              ))}
            </Pie>

            <Tooltip
              formatter={(value) => [
                `€${Number(value).toFixed(2)}`,
                'Spending',
              ]}
              contentStyle={{
                borderRadius: '12px',
                border: '1px solid #e5eeee',
                boxShadow: '0 5px 20px #20374415',
              }}
            />
          </PieChart>
        </ResponsiveContainer>

        <div className="category-donut-center">
          <strong>€{total.toFixed(2)}</strong>
          <span>Total spending</span>
        </div>
      </div>
    </div>
  )
}

export default CategoryDonutChart
