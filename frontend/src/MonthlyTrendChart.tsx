
import { useEffect, useState } from 'react'
import api from './api/client'

import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
  LabelList,
} from 'recharts'

interface MonthlySpending {
  month: string
  month_name: string
  amount: number
}

interface MonthlyTrendChartProps {
  year: number
  view: 'month' | 'year'
}

function MonthlyTrendChart({ year, view }: MonthlyTrendChartProps) {
  const [spendingData, setSpendingData] = useState<MonthlySpending[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const fetchSpendingData = async () => {
      try {
        setLoading(true)
        setError('')

        const response = await api.get<MonthlySpending[]>(
          `/analytics/monthly-spending?year=${year}`
        )

        let chartData = response.data

        if (view === 'month') {
          const selectedMonth = new Date().getMonth() + 1

          chartData = chartData.map((item) => ({
            ...item,
            amount:
              Number(item.month.split('-')[1]) === selectedMonth
                ? item.amount
                : 0,
          }))
        }

        setSpendingData(chartData)
      } catch (err) {
        console.error('Error fetching monthly trend:', err)
        setError('Unable to load monthly spending trend.')
      } finally {
        setLoading(false)
      }
    }

    fetchSpendingData()
  }, [year, view])

  if (loading) {
    return <div className="chart-message">Loading spending trend...</div>
  }

  if (error) {
    return <div className="chart-message chart-error">{error}</div>
  }

  if (spendingData.length === 0) {
    return <div className="chart-message">No monthly spending data yet.</div>
  }

  const currentAmount = spendingData[spendingData.length - 1].amount

  const previousAmount =
    spendingData.length > 1
      ? spendingData[spendingData.length - 2].amount
      : 0

  const percentageChange =
  previousAmount > 0 && currentAmount > 0
    ? ((currentAmount - previousAmount) / previousAmount) * 100
    : null

  return (
    <div className="monthly-trend-layout">
      <div className="monthly-trend-chart">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={spendingData}
            margin={{ top: 30, right: 12, left: 5, bottom: 5 }}
          >
            <CartesianGrid
              strokeDasharray="3 3"
              vertical={false}
              stroke="#e8eeee"
            />

            <XAxis
              dataKey="month_name"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#829198', fontSize: 12 }}
            />

            <YAxis
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#829198', fontSize: 11 }}
              tickFormatter={(value) => `€${value}`}
            />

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

            <Bar
              dataKey="amount"
              radius={[9, 9, 0, 0]}
              maxBarSize={55}
            >
              {spendingData.map((item, index) => (
                <Cell
                  key={item.month}
                  fill={
                    index === spendingData.length - 1
                      ? '#168c83'
                      : '#9bdcc9'
                  }
                />
              ))}

              <LabelList
                dataKey="amount"
                position="top"
                formatter={(value) => `€${Number(value).toFixed(0)}`}
                fill="#29494c"
                fontSize={11}
                fontWeight={600}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="monthly-trend-change">
        {view === 'year' ? (
          <>
            <strong>
              €{spendingData.reduce((total, item) => total + item.amount, 0).toFixed(2)}
            </strong>
            <span>Total spending in {year}</span>
          </>
        ) : percentageChange !== null ? (
          <>
            <strong
              className={
                percentageChange >= 0 ? 'trend-increase' : 'trend-decrease'
              }
            >
              {percentageChange >= 0 ? '↑' : '↓'}{' '}
              {Math.abs(percentageChange).toFixed(1)}%
            </strong>
            <span>vs. last month</span>
          </>
        ) : (
          <span>Not enough data to compare months</span>
        )}
      </div>
    </div>
  )
}

export default MonthlyTrendChart
