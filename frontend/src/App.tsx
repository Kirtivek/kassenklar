
import { useEffect, useState } from 'react'
import api from './api/client'
import './App.css'
import Settings from './Settings'
import { useSettings } from './useSettings'
import ProfileAvatar from './ProfileAvatar'
import Icon from './Icon'
import SuccessToast from './SuccessToast'
import AddExpense from './AddExpense'
import SpendingChart from './SpendingChart'
import CategoryDonutChart from './CategoryDonutChart'
import DashboardSummary from './DashboardSummary'
import MonthlyTrendChart from './MonthlyTrendChart'

interface Expense {
  id: number
  description: string
  category: string
  category_detail: string | null
  net_amount: string
  vat_rate: string
  vat_amount: string
  gross_amount: string
  created_at: string | null
}

interface CategorySpending {
  category: string
  amount: number
}

const pages = [
  { id: 'dashboard', title: 'Dashboard' },
  { id: 'transactions', title: 'Transactions' },
  { id: 'analytics', title: 'Analytics' },
  { id: 'categories', title: 'Categories' },
  { id: 'settings', title: 'Settings' },
] as const

function readRoute() {
  const [page, section] = window.location.hash.slice(1).split('/')
  return {
    activePage: pages.find((item) => item.id === page)?.id ?? 'dashboard',
    section,
  }
}

function App() {
  const settings = useSettings()
  const { firstName, lastName } = settings.profile
  const displayName = `${firstName} ${lastName}`.trim() || 'My Workspace'
  const [transactions, setTransactions] = useState<Expense[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null)
  const [showAddExpense, setShowAddExpense] = useState(false)
  const [{ activePage, section }, setRoute] = useState(readRoute)
  const [analyticsDate, setAnalyticsDate] = useState(new Date())
  const [analyticsView, setAnalyticsView] = useState<'month' | 'year'>('month')
  const [selectedAnalyticsYear, setSelectedAnalyticsYear] = useState(
    new Date().getFullYear()
  )

  // Transactions page controls
  const [transactionSearch, setTransactionSearch] = useState('')
  const [selectedFilterCategory, setSelectedFilterCategory] = useState('All')
  const [transactionSort, setTransactionSort] = useState('newest')

  const transactionCategories = [
  'Food & Drinks',
  'Education',
  'Health',
  'Home & Bills',
  'Transport',
  'Other',
]

  const [summaryRefresh, setSummaryRefresh] = useState(0)
  const [toastMessage, setToastMessage] = useState('')
  const [categorySpending, setCategorySpending] = useState<CategorySpending[]>([])

  // Category chart colours
  const categoryColorMap: Record<string, string> = {
    'Food & Drinks': '#168c83',
    Education: '#9b87d5',
    Health: '#5b9bd5',
    'Home & Bills': '#f29a62',
    Transport: '#8ba65b',
    Other: '#d66b9b',
  }

  // Categories displayed in the Analytics chart
  const analyticsCategories = [
  'Food & Drinks',
  'Education',
  'Health',
  'Home & Bills',
  'Transport',
  'Other',
]

  // Calculate spending for the selected month or year
  const monthlyCategorySpending = analyticsCategories.map((category) => {
    const amount = transactions
      .filter((expense) => {
        if (!expense.created_at) return false

        const expenseDate = new Date(expense.created_at)

        const matchesPeriod =
          analyticsView === 'year'
            ? expenseDate.getFullYear() === selectedAnalyticsYear
            : expenseDate.getMonth() === analyticsDate.getMonth() &&
              expenseDate.getFullYear() === analyticsDate.getFullYear()

        return expense.category === category && matchesPeriod
      })
      .reduce((total, expense) => total + Number(expense.gross_amount), 0)

    return { category, amount }
  })

  // Total spending for the selected period
  const selectedMonthTotal = monthlyCategorySpending.reduce(
    (total, item) => total + item.amount,
    0
  )

  // Transactions included in the selected period
  const selectedMonthTransactions = transactions.filter((expense) => {
    if (!expense.created_at || !analyticsCategories.includes(expense.category)) {
      return false
    }

    const expenseDate = new Date(expense.created_at)

    return analyticsView === 'year'
      ? expenseDate.getFullYear() === selectedAnalyticsYear
      : expenseDate.getMonth() === analyticsDate.getMonth() &&
          expenseDate.getFullYear() === analyticsDate.getFullYear()
  })

  const selectedMonthTransactionCount = selectedMonthTransactions.length

  const selectedMonthAverage =
    selectedMonthTransactionCount > 0
      ? selectedMonthTotal / selectedMonthTransactionCount
      : 0

  // Highest spending category
  const topSpendingCategory = monthlyCategorySpending.reduce(
    (highest, item) =>
      item.amount > highest.amount ? item : highest,
    monthlyCategorySpending[0]
  )

  // Percentage of spending in the top category
  const topCategoryPercentage =
    selectedMonthTotal > 0
      ? (topSpendingCategory.amount / selectedMonthTotal) * 100
      : 0

  // Navigate between months
  const changeAnalyticsMonth = (direction: number) => {
    setAnalyticsDate((previousDate) => {
      const newDate = new Date(previousDate)
      newDate.setMonth(newDate.getMonth() + direction)
      return newDate
    })
  }

  // Display selected month and year
  const analyticsMonthLabel = analyticsDate.toLocaleDateString('en-GB', {
    month: 'long',
    year: 'numeric',
  })

  // Fetch category spending
  const fetchCategorySpending = async () => {
    try {
      const response = await api.get(
        '/analytics/category-spending'
      )
      setCategorySpending(response.data)
    } catch (error) {
      console.error('Error fetching category spending:', error)
    }
  }

  // Fetch transactions
  const fetchExpenses = () => {
    setLoading(true)
    setError('')

    api
      .get<Expense[]>('/expenses')
      .then((response) => {
        setTransactions(response.data)
      })
      .catch(() => {
        setError('Unable to load recent transactions.')
      })
      .finally(() => {
        setLoading(false)
      })
  }

  // Load data when the app opens
  useEffect(() => {
    fetchExpenses()
    fetchCategorySpending()
  }, [])

  // Native hash links create history entries for both pages and Settings sections.
  useEffect(() => {
    const handleNavigation = () => {
      setRoute(readRoute())
      setSelectedCategory(null)
      setShowAddExpense(false)
    }

    window.addEventListener('hashchange', handleNavigation)
    return () => window.removeEventListener('hashchange', handleNavigation)
  }, [])

  // Format Euro amounts
  const formatEuro = (amount: string) => {
    return `€${Number(amount).toFixed(2)}`
  }

  // Format dates
  const formatDate = (date: string | null) => {
    if (!date) return '—'

    return new Date(date).toLocaleDateString('en-GB', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    })
  }

  // Refresh data after adding an expense
  const handleExpenseAdded = () => {
    setShowAddExpense(false)
    fetchExpenses()
    fetchCategorySpending()
    setSummaryRefresh((previous) => previous + 1)

    setToastMessage(
      'Your expense has been added to your transactions.'
    )
  }

  // Calculate total category spending
  const totalCategorySpending = categorySpending.reduce(
    (total, item) => total + item.amount,
    0
  )

  // Generate donut chart gradient
  let accumulatedPercentage = 0

  const categoryGradient =
    totalCategorySpending > 0
      ? `conic-gradient(${categorySpending
          .map((item) => {
            const start = accumulatedPercentage

            accumulatedPercentage +=
              (item.amount / totalCategorySpending) * 100

            const color =
              categoryColorMap[item.category] ?? '#9ca3af'

            return `${color} ${start}% ${accumulatedPercentage}%`
          })
          .join(', ')})`
      : '#e8eeee'

  // Search and filter transactions
  const filteredTransactions = transactions.filter((transaction) => {
    const matchesSearch =
      transaction.description
        .toLowerCase()
        .includes(transactionSearch.toLowerCase())

    const matchesCategory =
      selectedFilterCategory === 'All' ||
      transaction.category === selectedFilterCategory

    return matchesSearch && matchesCategory
  })

  // Sort transactions
  const sortedTransactions = [...filteredTransactions].sort((a, b) => {
    if (transactionSort === 'newest') {
      return (
        new Date(b.created_at || 0).getTime() -
        new Date(a.created_at || 0).getTime()
      )
    }

    if (transactionSort === 'oldest') {
      return (
        new Date(a.created_at || 0).getTime() -
        new Date(b.created_at || 0).getTime()
      )
    }

    if (transactionSort === 'highest') {
      return Number(b.gross_amount) - Number(a.gross_amount)
    }

    return Number(a.gross_amount) - Number(b.gross_amount)
  })

  // Average transaction amount
  const averageTransactionAmount =
    transactions.length > 0
      ? transactions.reduce(
          (total, transaction) =>
            total + Number(transaction.gross_amount),
          0
        ) / transactions.length
      : 0

  // Category-specific transactions
  const selectedTransactions = transactions.filter(
    (transaction) => transaction.category === selectedCategory
  )

  const categoryTotal = selectedTransactions.reduce(
    (total, transaction) =>
      total + Number(transaction.gross_amount),
    0
  )

  // Reusable expense modal
  const expenseModal = showAddExpense && (
    <div
      className="modal-overlay"
      onClick={() => setShowAddExpense(false)}
    >
      <div
        className="expense-modal"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-header">
          <div>
            <p className="modal-eyebrow">KASSENKLAR · EXPENSES</p>
            <h2>Add New Expense</h2>
            <p>Record and categorize your expense.</p>
          </div>

          <button
            className="modal-close"
            type="button"
            onClick={() => setShowAddExpense(false)}
            aria-label="Close modal"
          >
            ×
          </button>
        </div>

        <div className="modal-body">
          <AddExpense onExpenseAdded={handleExpenseAdded} />
        </div>
      </div>
    </div>
  )



  // Reusable horizontal navigation
  const sidebar = (
    <header className="app-navigation">
      <div className="brand">
        <div className="brand-icon">K</div>
        <div>
          <h2>KassenKlar</h2>
          <p>Expenses · Insights · Clarity</p>
        </div>
      </div>

      <nav className="navigation" aria-label="Main">
        {pages.map(({ id, title }) => (
          <a
            key={id}
            className={activePage === id ? 'nav-link active' : 'nav-link'}
            href={`#${id}`}
            aria-current={activePage === id ? 'page' : undefined}
            onClick={() => setSelectedCategory(null)}
          >
            <Icon name={id} size={16} />
            <span>{title}</span>
          </a>
        ))}
      </nav>

      <div className="sidebar-footer" title={displayName}>
        <ProfileAvatar profile={settings.profile} />
        <div>
          <strong>{displayName}</strong>
          <p>Personal expenses</p>
        </div>
      </div>
    </header>
  )


  // Reusable transaction table
  const transactionTable = (items: Expense[]) => (
    <div className="table-wrapper">
      <table>
        <thead>
          <tr>
            <th>Description</th>
            <th>Category</th>
            <th>Date</th>
            <th>Time</th>
            <th>Total Amount</th>
          </tr>
        </thead>

        <tbody>
          {loading && (
            <tr>
              <td colSpan={5}>Loading transactions...</td>
            </tr>
          )}

          {!loading && error && (
            <tr>
              <td colSpan={5}>{error}</td>
            </tr>
          )}

          {!loading && !error && items.length === 0 && (
            <tr>
              <td colSpan={5}>No transactions found.</td>
            </tr>
          )}

          {!loading &&
            !error &&
            items.map((transaction) => (
              <tr key={transaction.id}>
                <td>{transaction.description}</td>

                <td>
                  <span className="category-badge">
                    {transaction.category === 'Other' &&
                    transaction.category_detail
                      ? `Other (${transaction.category_detail})`
                      : transaction.category}
                  </span>
                </td>

                <td>{formatDate(transaction.created_at)}</td>

                <td>
                  {transaction.created_at
                    ? new Date(transaction.created_at).toLocaleTimeString(
                        'de-DE',
                        {
                          hour: '2-digit',
                          minute: '2-digit',
                        }
                      )
                    : '—'}
                </td>

                <td className="total-amount">
                  {formatEuro(transaction.gross_amount)}
                </td>
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  )

  // Category page colour themes
  const categoryThemes: Record<
    string,
    { className: string; icon: string; subtitle: string }
  > = {
    'Food & Drinks': {
      className: 'food-theme',
      icon: '🥑',
      subtitle: 'Your spending, served at a glance.',
    },
    Education: {
      className: 'education-theme',
      icon: '📚',
      subtitle: 'Investing in knowledge and learning.',
    },
    Health: {
      className: 'health-theme',
      icon: '💙',
      subtitle: 'Keeping track of your wellbeing expenses.',
    },
    'Home & Bills': {
      className: 'home-theme',
      icon: '🏡',
      subtitle: 'Everything that keeps your home running.',
    },
    Transport: {
      className: 'transport-theme',
      icon: '🚆',
      subtitle: 'Your travel and transportation expenses.',
    },
    Other: {
      className: 'other-theme',
      icon: '✨',
      subtitle: 'Everything else, neatly organised.',
    },
  }

  // Handle null selectedCategory safely
  const currentTheme =
    categoryThemes[selectedCategory ?? 'Other'] ?? categoryThemes.Other

  const categoryAverage =
    selectedTransactions.length > 0
      ? categoryTotal / selectedTransactions.length
      : 0

  // Calculate spending totals for the Categories overview
      const categoryOverview = transactionCategories.map((category) => {
        const categoryTransactions = transactions.filter(
          (transaction) => transaction.category === category
        )

        const amount = categoryTransactions.reduce(
          (total, transaction) =>
            total + Number(transaction.gross_amount),
          0
        )

        return {
          category,
          amount,
          count: categoryTransactions.length,
          ...categoryThemes[category],
        }
      })

      const overallCategoryTotal = categoryOverview.reduce(
        (total, category) => total + category.amount,
        0
      )

      const topCategory = categoryOverview.reduce(
      (top, current) =>
        current.amount > top.amount ? current : top,
      categoryOverview[0]
      )

  if (activePage === 'settings') {
    return (
      <div className="app-shell">
        {sidebar}
        <Settings section={section} settings={settings} />
      </div>
    )
  }

  // Selected category page
  if (selectedCategory) {
    return (
      <div className="app-shell">
        {sidebar}

        <main className="main-content category-page">
          <header className="topbar">
            <div>
              <p className="eyebrow">YOUR CATEGORY REPORT</p>
              <h1>{selectedCategory}</h1>
              <p className="subtitle">
                Explore your spending in this category.
              </p>
            </div>

             <button
              className="add-button"
              onClick={() => setSelectedCategory(null)}
            >
              {activePage === 'categories'
                ? '← Back to Categories'
                : '← Back to Dashboard'}
            </button>
          </header>

          <section className={`category-hero ${currentTheme.className}`}>
            <div className="category-hero-content">
              <span className="category-hero-icon">
                {currentTheme.icon}
              </span>

              <div>
                <p>YOUR SPENDING SNAPSHOT</p>
                <h2>{selectedCategory}</h2>
                <span>{currentTheme.subtitle}</span>
              </div>
            </div>

            <div className="category-hero-total">
              <span>Total spent</span>
              <strong>€{categoryTotal.toFixed(2)}</strong>
              <small>
                {selectedTransactions.length} recorded transactions
              </small>
            </div>
          </section>

          <section className="category-stats-grid">
            <div className="category-stat-card category-total-card">
              <div className="category-stat-icon">💰</div>
              <div>
                <p>Total Expenses</p>
                <h2>€{categoryTotal.toFixed(2)}</h2>
                <span>Across all transactions</span>
              </div>
            </div>

            <div className="category-stat-card category-average-card">
              <div className="category-stat-icon">📊</div>
              <div>
                <p>Average per Transaction</p>
                <h2>€{categoryAverage.toFixed(2)}</h2>
                <span>Average expense amount</span>
              </div>
            </div>
          </section>

          <section className="panel transactions-panel category-history-panel">
            <div className="panel-header">
              <div>
                <h2>Transaction History</h2>
                <p>
                  All your {selectedCategory.toLowerCase()} transactions
                </p>
              </div>

              <span className="category-record-count">
                {selectedTransactions.length} records
              </span>
            </div>

            {transactionTable(selectedTransactions)}
          </section>
        </main>
      </div>
    )
  }

    // Categories overview page
  if (activePage === 'categories') {
    return (
      <div className="app-shell">
        {sidebar}

        <main className="main-content categories-page">
          <header className="topbar">
            <div>
              <p className="eyebrow">YOUR SPENDING OVERVIEW</p>
              <h1>Categories</h1>
              <p className="subtitle">
                Explore where your money goes, one category at a time.
              </p>
            </div>
          </header>

          <section className="categories-summary">
          <div>
            <span>Categories</span>
            <h2>{transactionCategories.length}</h2>
          </div>

          <div>
            <span>Total Spending</span>
            <h2>€{overallCategoryTotal.toFixed(2)}</h2>
          </div>

          <div>
            <span>Transactions</span>
            <h2>{transactions.length}</h2>
          </div>

          <div>
            <span>Top Category</span>
            <h2>{topCategory.category}</h2>
          </div>
        </section>

          {/* Spending chart and category insights */}
          <section className="categories-analysis-grid">

            <div className="panel analytics-category-panel">
              <div className="panel-header">
                <div>
                  <h2>Spending by Category</h2>
                  <p>See how your total expenses are distributed.</p>
                </div>
              </div>

              <div className="analytics-donut-layout">
                <CategoryDonutChart
                  data={categoryOverview.map((item) => ({
                    category: item.category,
                    amount: item.amount,
                  }))}
                  total={overallCategoryTotal}
                />

                <div className="analytics-donut-legend">
                  {categoryOverview.map((item) => {
                    const percentage =
                      overallCategoryTotal > 0
                        ? (item.amount / overallCategoryTotal) * 100
                        : 0

                    return (
                      <div
                        className="analytics-donut-item"
                        key={item.category}
                      >
                        <div className="analytics-donut-item-info">
                          <span
                            className="analytics-donut-dot"
                            style={{
                              backgroundColor: categoryColorMap[item.category],
                            }}
                          />

                          <div>
                            <strong>{item.category}</strong>
                            <span>€{item.amount.toFixed(2)}</span>
                          </div>
                        </div>

                        <div className="analytics-donut-progress-track">
                          <div
                            className="analytics-donut-progress"
                            style={{
                              width: `${percentage}%`,
                              backgroundColor: categoryColorMap[item.category],
                            }}
                          />
                        </div>

                        <span className="analytics-donut-percentage">
                          {percentage.toFixed(1)}%
                        </span>
                      </div>
                    )
                  })}
                </div>
              </div>

              <div className="analytics-chart-total">
                <span>Total spending</span>
                <strong>€{overallCategoryTotal.toFixed(2)}</strong>
              </div>
            </div>

            <div className="panel category-insights-panel">
              <div className="panel-header">
                <div>
                  <h2>Category Insights</h2>
                  <p>A quick look at your spending habits.</p>
                </div>
              </div>

              <div className="category-insight-item">
                <span>🍽️</span>
                <p>
                  <strong>{topCategory.category}</strong> is your largest spending category.
                </p>
              </div>

              <div className="category-insight-item">
                <span>📊</span>
                <p>
                  You have recorded <strong>{transactions.length}</strong> transactions
                  across four categories.
                </p>
              </div>

              <div className="category-insight-item">
                <span>💶</span>
                <p>
                  Your average expense is{' '}
                  <strong>
                    €{transactions.length > 0
                      ? (overallCategoryTotal / transactions.length).toFixed(2)
                      : '0.00'}
                  </strong>.
                </p>
              </div>
            </div>

          </section>

          {/* All Categories */}
          <section className="all-categories-section">
            <div className="all-categories-header">
              <h2>All Categories</h2>
            </div>

            <div className="category-compact-grid">
              {categoryOverview.map((item) => {
                const percentage =
                  overallCategoryTotal > 0
                    ? (item.amount / overallCategoryTotal) * 100
                    : 0

                return (
                  <button
                    key={item.category}
                    className={`category-compact-card ${item.className}`}
                    onClick={() => setSelectedCategory(item.category)}
                  >
                    <span className="compact-category-icon">
                      {item.icon}
                    </span>

                    <div className="compact-category-info">
                      <strong>{item.category}</strong>
                      <h3>€{item.amount.toFixed(2)}</h3>
                      <span>{percentage.toFixed(1)}% of total</span>
                    </div>

                    <span className="compact-category-arrow">›</span>

                    <span className="compact-transaction-count">
                      ↔ {item.count} transactions
                    </span>
                  </button>
                )
              })}
            </div>
          </section>
        </main>
      </div>
    )
  }

  // Analytics page
  if (activePage === 'analytics') {
    return (
      <div className="app-shell">
        {sidebar}

        <main className="main-content">
          <header className="topbar">
            <div>
              <p className="eyebrow">FINANCIAL INSIGHTS</p>
              <h1>Analytics</h1>
              <p className="subtitle">
                Understand your spending and financial habits.
              </p>
            </div>
            <header className="topbar">

            <div className="analytics-view-toggle">
              <button
                className={analyticsView === 'month' ? 'active' : ''}
                onClick={() => setAnalyticsView('month')}
              >
                Month
              </button>

              <button
                className={analyticsView === 'year' ? 'active' : ''}
                onClick={() => setAnalyticsView('year')}
              >
                Year
              </button>
            </div>
          </header>
          </header>





          {/* Overview cards */}
          <section className="analytics-overview-grid">
            <div className="analytics-overview-card">
              <div className="analytics-overview-icon teal-icon">
                <span>€</span>
              </div>
              <div>
                <p>{analyticsView === 'year' ? 'Yearly Spending' : 'Monthly Spending'}</p>
                <h2>€{selectedMonthTotal.toFixed(2)}</h2>
                <span>
                  {analyticsView === 'year'
                    ? `Total expenses in ${selectedAnalyticsYear}`
                    : 'Total expenses this month'}
                </span>
              </div>
            </div>

            <div className="analytics-overview-card">
              <div className="analytics-overview-icon purple-icon">
                <span>▤</span>
              </div>
              <div>
                <p>Transactions</p>
                <h2>{selectedMonthTransactionCount}</h2>
                <span>
                  {analyticsView === 'year'
                    ? 'Expenses recorded this year'
                    : 'Expenses recorded this month'}
                </span>
              </div>
            </div>
          </section>

          {/* Spending by category */}
          <section className="panel analytics-category-panel">
            <div className="panel-header analytics-chart-header">
              <div>
                <h2>Spending by Category</h2>
                <p>
                  {analyticsView === 'year'
                    ? 'Compare your expenses for the selected year'
                    : 'Compare your expenses for the selected month'}
                </p>
              </div>

              {analyticsView === 'month' ? (
                <div className="analytics-month-navigation">
                  <button
                    className="month-nav-button"
                    onClick={() => changeAnalyticsMonth(-1)}
                    aria-label="Previous month"
                  >
                    ‹
                  </button>

                  <span>{analyticsMonthLabel}</span>

                  <button
                    className="month-nav-button"
                    onClick={() => changeAnalyticsMonth(1)}
                    aria-label="Next month"
                  >
                    ›
                  </button>
                </div>
              ) : (
                <div className="analytics-month-navigation">
                  <button
                    className="month-nav-button"
                    onClick={() => setSelectedAnalyticsYear((year) => year - 1)}
                    aria-label="Previous year"
                  >
                    ‹
                  </button>

                  <span>{selectedAnalyticsYear}</span>

                  <button
                    className="month-nav-button"
                    onClick={() => setSelectedAnalyticsYear((year) => year + 1)}
                    aria-label="Next year"
                  >
                    ›
                  </button>
                </div>
              )}
            </div>

            <div className="analytics-donut-layout">
              <CategoryDonutChart
                data={monthlyCategorySpending}
                total={selectedMonthTotal}
              />

              <div className="analytics-donut-legend">
                {monthlyCategorySpending.map((item) => {
                  const percentage =
                    selectedMonthTotal > 0
                      ? (item.amount / selectedMonthTotal) * 100
                      : 0

                  return (
                    <div
                      className="analytics-donut-item"
                      key={item.category}
                    >
                      <div className="analytics-donut-item-info">
                        <span
                          className="analytics-donut-dot"
                          style={{
                            backgroundColor: categoryColorMap[item.category],
                          }}
                        />

                        <div>
                          <strong>{item.category}</strong>
                          <span>€{item.amount.toFixed(2)}</span>
                        </div>
                      </div>

                      <div className="analytics-donut-progress-track">
                        <div
                          className="analytics-donut-progress"
                          style={{
                            width: `${percentage}%`,
                            backgroundColor: categoryColorMap[item.category],
                          }}
                        />
                      </div>

                      <span className="analytics-donut-percentage">
                        {percentage.toFixed(1)}%
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>

            <div className="analytics-chart-total">
              <span>Total spending</span>
              <strong>€{selectedMonthTotal.toFixed(2)}</strong>
            </div>
          </section>

          {/* Monthly / Yearly Insights */}
          <section className="analytics-insights-section">
            <div className="analytics-section-heading">
              <div>
                <h2>
                  {analyticsView === 'year' ? 'Yearly Insights' : 'Monthly Insights'}
                </h2>
                <p>Understand your spending habits</p>
              </div>
              <span className="analytics-auto-badge">Auto-calculated</span>
            </div>

            <div className="analytics-top-category">
              <div className="analytics-top-category-heading">
                <span className="analytics-trophy">🏆</span>
                <h3>Your biggest spending category</h3>
              </div>

              <h2>
                {selectedMonthTotal > 0
                  ? topSpendingCategory.category
                  : 'No spending yet'}
              </h2>

              <div className="analytics-top-category-info">
                <span>Share of spending</span>
                <strong>{topCategoryPercentage.toFixed(1)}%</strong>
              </div>

              <div className="analytics-top-category-track">
                <div
                  className="analytics-top-category-progress"
                  style={{
                    width: `${topCategoryPercentage}%`,
                  }}
                />
              </div>
            </div>

            <div className="analytics-insights-grid">
              <div className="analytics-insight-card average-insight-card">
                <div className="analytics-insight-icon purple-icon">
                  <span>▦</span>
                </div>
                <p>Average per transaction</p>
                <h3>€{selectedMonthAverage.toFixed(2)}</h3>
              </div>

              <div className="analytics-insight-card transaction-insight-card">
                <div className="analytics-insight-icon orange-icon">
                  <span>▦</span>
                </div>
                <p>Transactions {analyticsView === 'year' ? 'this year' : 'this month'}</p>
                <h3>{selectedMonthTransactionCount}</h3>
              </div>
            </div>

            <div className="analytics-observation-card">
              <div className="analytics-observation-heading">
                <span>💡</span>
                <h3>Spending observation</h3>
              </div>

              <p>
                {selectedMonthTotal > 0
                  ? `${topSpendingCategory.category} accounts for the largest share of your spending ${analyticsView === 'year' ? 'this year' : 'this month'}.`
                  : 'Add expenses to discover your spending habits.'}
              </p>
            </div>
          </section>

          {/* Monthly Spending Trend */}
          <section className="panel monthly-trend-panel">
            <div className="panel-header">
              <div>
                <h2>
                  {analyticsView === 'year'
                    ? 'Monthly Spending Trend'
                    : 'Monthly Spending Trend'}
                </h2>
                <p>
                  {analyticsView === 'year'
                    ? `Your spending across all 12 months of ${selectedAnalyticsYear}`
                    : 'Your total spending over the last 6 months'}
                </p>
              </div>
            </div>
            <MonthlyTrendChart
              year={selectedAnalyticsYear}
              view={analyticsView}
            />
          </section>
        </main>
      </div>
    )
  }

  // Complete Transactions page
  if (activePage === 'transactions') {
    return (
      <div className="app-shell">
        {sidebar}

        <main className="main-content">
          <header className="topbar">
            <div>
              <p className="eyebrow">YOUR FINANCES</p>
              <h1>Transactions</h1>
              <p className="subtitle">
                Review and manage all your recorded expenses.
              </p>
            </div>

            <button
              className="add-button"
              onClick={() => setShowAddExpense(true)}
            >
              + Add Expense
            </button>
          </header>

          {expenseModal}

          <section className="transactions-page">
            {/* Summary cards */}
            <div className="transaction-summary-grid">
              <div className="transaction-summary-card">
                <div className="summary-icon teal-icon">€</div>
                <div>
                  <p>Total Expenses</p>
                  <h2>
                    {formatEuro(
                      String(
                        transactions.reduce(
                          (total, item) =>
                            total + Number(item.gross_amount),
                          0
                        )
                      )
                    )}
                  </h2>
                </div>
              </div>

              <div className="transaction-summary-card">
                <div className="summary-icon purple-icon">▤</div>
                <div>
                  <p>Transactions</p>
                  <h2>{transactions.length}</h2>
                </div>
              </div>

              <div className="transaction-summary-card">
                <div className="summary-icon peach-icon">↗</div>
                <div>
                  <p>Average per Transaction</p>
                  <h2>{formatEuro(String(averageTransactionAmount))}</h2>
                </div>
              </div>
            </div>

            {/* Transaction history */}
            <section className="panel transactions-panel">
              <div className="panel-header transaction-history-header">
                <div>
                  <h2>All Transactions</h2>
                  <p>
                    {filteredTransactions.length} matching transactions
                  </p>
                </div>

                <div className="transaction-sort">
                  <label htmlFor="transaction-sort">Sort by</label>

                  <select
                    id="transaction-sort"
                    value={transactionSort}
                    onChange={(event) => {
                      setTransactionSort(event.target.value)
                    }}
                  >
                    <option value="newest">Newest first</option>
                    <option value="oldest">Oldest first</option>
                    <option value="highest">Highest amount</option>
                    <option value="lowest">Lowest amount</option>
                  </select>
                </div>
              </div>

              {/* Search */}
              <div className="transaction-search">
                <span>⌕</span>

                <input
                  type="text"
                  placeholder="Search transactions..."
                  value={transactionSearch}
                  onChange={(event) => {
                    setTransactionSearch(event.target.value)
                  }}
                />
              </div>

              {/* Category filters */}
              <div className="transaction-filters">
                <button
                  className={
                    selectedFilterCategory === 'All'
                      ? 'filter-pill selected'
                      : 'filter-pill'
                  }
                  onClick={() => {
                    setSelectedFilterCategory('All')
                  }}
                >
                  All ({transactions.length})
                </button>

                {transactionCategories.map((category) => {
                  const count = transactions.filter(
                    (item) => item.category === category
                  ).length

                  return (
                    <button
                      key={category}
                      className={
                        selectedFilterCategory === category
                          ? 'filter-pill selected'
                          : 'filter-pill'
                      }
                      onClick={() => {
                        setSelectedFilterCategory(category)
                      }}
                    >
                      {category} ({count})
                    </button>
                  )
                })}
              </div>

              {/* Scrollable transactions table */}
              <div className="transaction-scroll-area">
                {transactionTable(sortedTransactions)}
              </div>
            </section>
          </section>
        </main>
      </div>
    )
  }

  // Main Dashboard
  return (
    <div className="app-shell">
      {/* Success notification */}
      {toastMessage && (
        <SuccessToast
          message={toastMessage}
          onClose={() => setToastMessage('')}
        />
      )}

      {sidebar}

      <main className="main-content">
        {/* Dashboard header */}
        <header className="topbar">
          <div>
            <p className="eyebrow">
              FINANCIAL OVERVIEW · NOVEMBER 2026
            </p>

            <h1>
              Welcome to <span>KassenKlar</span>
            </h1>

            <p className="subtitle">
              Manage your expenses and keep your finances clear.
            </p>
          </div>

          <button
            className="add-button"
            onClick={() => setShowAddExpense(true)}
          >
            + Add Expense
          </button>
        </header>

        {/* Financial summary */}
        <DashboardSummary key={summaryRefresh} />

        {/* Add Expense modal */}
        {expenseModal}

        {/* Dashboard analytics */}
        <section className="analytics-grid">
          {/* Monthly spending */}
          <div className="panel spending-panel">
            <div className="panel-header">
              <div>
                <h2>Monthly Spending</h2>
                <p>Your spending throughout the year</p>
              </div>

              <span className="period-label">This year</span>
            </div>

            <SpendingChart />
          </div>

          {/* Category spending */}
          <div className="panel category-panel">
            <div className="panel-header">
              <div>
                <h2>Spending by Category</h2>
                <p>Where your money goes</p>
              </div>
            </div>

            <div className="category-content">
              <div
                className="donut-chart"
                style={{ background: categoryGradient }}
              >
                <div className="donut-center">
                  <strong>
                    €{totalCategorySpending.toFixed(2)}
                  </strong>
                  <span>Total</span>
                </div>
              </div>

              <div className="category-list">
                {categorySpending.map((item) => (
                  <div
                    key={item.category}
                    className="category-clickable"
                    onClick={() => setSelectedCategory(item.category)}
                    title={`View ${item.category} transactions`}
                  >
                    <span
                      style={{
                        color:
                          categoryColorMap[item.category] ?? '#9ca3af',
                      }}
                    >
                      ● {item.category}
                    </span>

                    <strong>€{item.amount.toFixed(2)}</strong>
                  </div>
                ))}

                {categorySpending.length === 0 && (
                  <p>No category expenses yet.</p>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* Recent transactions */}
        <section className="panel transactions-panel">
          <div className="panel-header">
            <div>
              <h2>Recent Transactions</h2>
              <p>Your latest recorded expenses</p>
            </div>

              <a className="view-all-button" href="#transactions">
                View all →
              </a>
          </div>

          {transactionTable(transactions.slice(0, 5))}
        </section>
      </main>
    </div>
  )
}

export default App
