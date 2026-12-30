//
// This is only a SKELETON file for the 'Rest API' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class RestAPI {
  constructor(db) {
    this.db = db || {
      users: {},
    };
  }

  get(url) {
    if (url === '/users') {
      const params = new URLSearchParams(url.split('?')[1] || '');
      const userNames = params.getAll('users');
      const users = Object.values(this.db.users);

      if (userNames.length > 0) {
        return {
          users: users
            .filter((u) => userNames.includes(u.name))
            .sort((a, b) => a.name.localeCompare(b.name)),
        };
      }

      return {
        users: users.sort((a, b) => a.name.localeCompare(b.name)),
      };
    }
    return null;
  }

  post(url, payload) {
    if (url === '/add') {
      const { user } = payload;
      if (!this.db.users[user]) {
        this.db.users[user] = {
          name: user,
          owes: {},
          owed_by: {},
          balance: 0,
        };
        return this.db.users[user];
      }
      return null;
    }

    if (url === '/iou') {
      const { lender, borrower, amount } = payload;
      if (!this.db.users[lender] || !this.db.users[borrower]) {
        return null;
      }

      const lenderUser = this.db.users[lender];
      const borrowerUser = this.db.users[borrower];

      // Logic to handle IOU with netting
      // Borrower owes Lender 'amount'
      
      // Check if Borrower already owes Lender
      if (borrowerUser.owes[lender]) {
        const existingDebt = borrowerUser.owes[lender];
        if (existingDebt > amount) {
          borrowerUser.owes[lender] -= amount;
          borrowerUser.balance += amount;
          lenderUser.balance -= amount;
          // lenderUser.owed_by[borrower] -= amount; // Consistency
        } else {
          // Debt is cleared or reversed
          lenderUser.balance += existingDebt;
          borrowerUser.balance -= existingDebt;
          delete borrowerUser.owes[lender];
          
          const newDebt = amount - existingDebt;
          if (newDebt > 0) {
            if (!lenderUser.owed_by[borrower]) lenderUser.owed_by[borrower] = 0;
            lenderUser.owed_by[borrower] += newDebt;
            lenderUser.balance += newDebt;
            borrowerUser.balance -= newDebt;
          }
        }
      } 
      // Check if Lender already owes Borrower (i.e., Borrower is owed by Lender)
      else if (lenderUser.owes[borrower]) {
        const existingDebt = lenderUser.owes[borrower];
        if (existingDebt > amount) {
          lenderUser.owes[borrower] -= amount;
          lenderUser.balance += amount;
          borrowerUser.balance -= amount;
        } else {
          borrowerUser.balance += existingDebt;
          lenderUser.balance -= existingDebt;
          delete lenderUser.owes[borrower];
          
          const newDebt = amount - existingDebt;
          if (newDebt > 0) {
            if (!borrowerUser.owes[lender]) borrowerUser.owes[lender] = 0;
            borrowerUser.owes[lender] += newDebt;
            borrowerUser.balance -= newDebt;
            lenderUser.balance += newDebt;
          }
        }
      }
      // No existing debt between them
      else {
        if (!borrowerUser.owes[lender]) borrowerUser.owes[lender] = 0;
        borrowerUser.owes[lender] += amount;
        borrowerUser.balance -= amount;
        
        if (!lenderUser.owed_by[borrower]) lenderUser.owed_by[borrower] = 0;
        lenderUser.owed_by[borrower] += amount;
        lenderUser.balance += amount;
      }

      return {
        users: [lenderUser, borrowerUser].sort((a, b) => a.name.localeCompare(b.name)),
      };
    }
    return null;
  }
}
